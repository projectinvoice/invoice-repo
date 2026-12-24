"""
Tests des plans d'abonnement gérés depuis l'administration Django (modèle SubscriptionPlan).

Objectif : ajouter, modifier ou retirer un plan dans l'admin suffit — sans toucher au code —
pour que l'inscription, la page Tarifs, la page « Mon abonnement », le paiement MoneyFusion
et la limite de vendeurs s'adaptent.
"""
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (
    Agent, Subscription, SubscriptionPayment, SubscriptionPlan, TRIAL_DURATION_DAYS,
    get_offer, list_offers,
)

User = get_user_model()


def make_company(username='societe', plan='essential_monthly'):
    company = User.objects.create_user(
        username=username, password='Password123!', company_name=f'Société {username}',
        default_currency='XOF', is_active=True,
    )
    subscription = Subscription.objects.create(
        company=company, plan=plan,
        trial_end_date=timezone.now() + timezone.timedelta(days=TRIAL_DURATION_DAYS),
    )
    return company, subscription


def make_plan(**overrides):
    data = dict(
        code='pro', name='Pro', max_agents=25, price_monthly=Decimal('12000'), price_annual=Decimal('100000'),
        features="**25 vendeurs** inclus\nSupport dédié", target="Pour les équipes qui grandissent.",
        order=3, is_active=True,
    )
    data.update(overrides)
    return SubscriptionPlan.objects.create(**data)


class SeededPlansTests(TestCase):
    """La migration crée les plans actuels avec exactement les mêmes prix qu'avant."""

    def test_current_plans_are_seeded(self):
        essential = SubscriptionPlan.objects.get(code='essential')
        business = SubscriptionPlan.objects.get(code='business')
        self.assertEqual((essential.price_monthly, essential.price_annual, essential.max_agents),
                         (Decimal('6000'), Decimal('50000'), 10))
        self.assertEqual((business.price_monthly, business.price_annual, business.max_agents),
                         (Decimal('8000'), Decimal('60000'), None))
        self.assertTrue(essential.is_active and business.is_active)
        self.assertTrue(business.is_featured)

    def test_old_test_plan_is_kept_but_inactive(self):
        test_plan = SubscriptionPlan.objects.get(code='test')
        self.assertFalse(test_plan.is_active)
        self.assertEqual(get_offer('test').price, Decimal('200'))
        self.assertIsNone(get_offer('test', only_active=True))

    def test_legacy_codes_still_resolve(self):
        self.assertEqual(get_offer('monthly').code, 'essential_monthly')
        self.assertEqual(get_offer('annual').code, 'essential_annual')
        self.assertEqual(get_offer('monthly').price, Decimal('6000'))

    def test_invalid_codes_return_none(self):
        for code in ('', None, 'inconnu_monthly', 'essential_weekly', 'essential', 'monthly_monthly_x'):
            self.assertIsNone(get_offer(code), code)

    def test_default_offers_order(self):
        codes = [offer.code for offer in list_offers()]
        self.assertEqual(codes, ['essential_monthly', 'essential_annual', 'business_monthly', 'business_annual'])

    def test_annual_savings_match_previous_badges(self):
        self.assertEqual(get_offer('essential_annual').savings, Decimal('22000'))
        self.assertEqual(get_offer('business_annual').savings, Decimal('36000'))
        self.assertIsNone(get_offer('essential_monthly').savings)


class PlanModelTests(TestCase):
    def test_plan_without_any_price_is_invalid(self):
        from django.core.exceptions import ValidationError
        plan = SubscriptionPlan(code='vide', name='Vide')
        with self.assertRaises(ValidationError):
            plan.full_clean()

    def test_code_cannot_contain_underscore_or_uppercase(self):
        from django.core.exceptions import ValidationError
        for bad in ('pro_plus', 'Pro', 'pro plus', ''):
            plan = SubscriptionPlan(code=bad, name='X', price_monthly=Decimal('1000'))
            with self.assertRaises(ValidationError, msg=bad):
                plan.full_clean()

    def test_hyphenated_code_works_end_to_end(self):
        make_plan(code='pro-plus', name='Pro Plus')
        offer = get_offer('pro-plus_annual')
        self.assertIsNotNone(offer)
        self.assertEqual(offer.plan.code, 'pro-plus')
        self.assertEqual(offer.period, 'annual')

    def test_plan_available_in_only_one_period(self):
        make_plan(code='mensuel', name='Mensuel seul', price_annual=None)
        self.assertEqual([o.code for o in list_offers() if o.plan.code == 'mensuel'], ['mensuel_monthly'])
        self.assertIsNone(get_offer('mensuel_annual'))

    def test_eur_usd_display_prices_match_previous_values(self):
        essential = SubscriptionPlan.objects.get(code='essential')
        self.assertEqual(essential.display_price('monthly', 'EUR'), Decimal('9.15'))
        self.assertEqual(essential.display_price('annual', 'EUR'), Decimal('76.22'))
        self.assertEqual(essential.display_price('monthly', 'USD'), Decimal('10.00'))
        self.assertEqual(essential.display_price('annual', 'USD'), Decimal('83.33'))
        business = SubscriptionPlan.objects.get(code='business')
        self.assertEqual(business.display_price('monthly', 'EUR'), Decimal('12.20'))
        self.assertEqual(business.display_price('annual', 'USD'), Decimal('100.00'))

    def test_features_list_ignores_blank_lines(self):
        plan = make_plan(features="A\n\n  B  \n")
        self.assertEqual(plan.features_list, ['A', 'B'])


class SubscriptionBehaviourTests(TestCase):
    def test_plan_display_for_new_and_legacy_codes(self):
        make_plan()
        _, sub = make_company('a', plan='pro_annual')
        self.assertEqual(sub.get_plan_display(), 'Pro — Annuel')
        sub.plan = 'monthly'
        self.assertEqual(sub.get_plan_display(), 'Essentiel — Mensuel')
        sub.plan = 'code-inconnu'
        self.assertEqual(sub.get_plan_display(), 'code-inconnu')

    def test_price_property(self):
        make_plan()
        _, sub = make_company('b', plan='pro_monthly')
        self.assertEqual(sub.price, Decimal('12000'))

    def test_extension_duration_follows_period(self):
        make_plan()
        for plan_code, days in (('pro_monthly', 30), ('pro_annual', 365), ('annual', 365), ('monthly', 30), ('essential_annual', 365)):
            company, sub = make_company(f'c-{plan_code}', plan=plan_code)
            before = timezone.now()
            sub.extend_after_payment()
            delta = sub.active_until - before
            self.assertAlmostEqual(delta.total_seconds() / 86400, days, delta=0.01, msg=plan_code)

    def test_extension_works_even_if_plan_was_deleted(self):
        company, sub = make_company('d', plan='disparu_annual')
        sub.extend_after_payment()
        self.assertGreater((sub.active_until - timezone.now()).days, 360)

    def test_seller_limit_follows_plan(self):
        make_plan(code='mini', name='Mini', max_agents=2, price_monthly=Decimal('3000'), price_annual=None, order=0)
        company, sub = make_company('e', plan='mini_monthly')
        self.assertEqual(sub.max_agents_allowed, 2)
        for i in range(2):
            Agent.objects.create(company=company, name=f'V{i}', phone=f'7700000{i}')
        allowed, message = sub.can_add_agent()
        self.assertFalse(allowed)
        self.assertIn("plan Mini autorise au maximum 2 vendeurs", message)
        # Le plan supérieur le plus proche est suggéré (Essentiel : 10 vendeurs)
        self.assertIn("passez au plan Essentiel", message)

    def test_unlimited_plan_has_no_limit(self):
        company, sub = make_company('f', plan='business_annual')
        self.assertIsNone(sub.max_agents_allowed)
        self.assertTrue(sub.is_business_plan)
        for i in range(12):
            Agent.objects.create(company=company, name=f'V{i}', phone=f'7710000{i:02d}')
        self.assertTrue(sub.can_add_agent()[0])

    def test_unknown_plan_falls_back_to_default_limit(self):
        _, sub = make_company('g', plan='ancien-inconnu_monthly')
        self.assertEqual(sub.max_agents_allowed, 10)

    def test_changing_plan_limit_in_admin_applies_immediately(self):
        company, sub = make_company('h', plan='essential_monthly')
        for i in range(10):
            Agent.objects.create(company=company, name=f'V{i}', phone=f'7720000{i:02d}')
        self.assertFalse(Subscription.objects.get(pk=sub.pk).can_add_agent()[0])
        SubscriptionPlan.objects.filter(code='essential').update(max_agents=15)
        self.assertTrue(Subscription.objects.get(pk=sub.pk).can_add_agent()[0])

    def test_seller_limit_api_message_for_current_plans(self):
        """Le message historique est conservé à l'identique pour Essentiel -> Business."""
        company, sub = make_company('i', plan='essential_monthly')
        for i in range(10):
            Agent.objects.create(company=company, name=f'V{i}', phone=f'7730000{i:02d}')
        self.client.force_login(company)
        resp = self.client.post(reverse('add_agent'), {'name': 'Onzième', 'phone': '779999999'})
        self.assertEqual(resp.status_code, 403)
        self.assertIn("plan Essentiel autorise au maximum 10 vendeurs", resp.json()['error'])
        self.assertIn("passez au plan Business", resp.json()['error'])


class PublicPagesTests(TestCase):
    def test_pricing_page_shows_new_plan_and_hides_inactive_ones(self):
        make_plan()
        make_plan(code='cache', name='Plan Caché', is_active=False, order=9)
        content = self.client.get(reverse('pricing')).content.decode()
        self.assertIn('Plan Pro', content)
        self.assertIn('12 000', content)
        self.assertIn('<strong>25 vendeurs</strong> inclus', content)  # **gras** converti
        self.assertIn('Support dédié', content)
        self.assertNotIn('Plan Caché', content)
        self.assertNotIn('Test temporaire', content)
        # 3 plans actifs : la grille s'élargit
        self.assertIn('max-width:1120px', content)

    def test_pricing_page_escapes_html_in_features(self):
        make_plan(features="<script>alert(1)</script> **gras**")
        content = self.client.get(reverse('pricing')).content.decode()
        self.assertNotIn('<script>alert(1)</script>', content)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt; <strong>gras</strong>', content)

    def test_pricing_page_data_contains_prices_in_every_currency(self):
        make_plan(price_annual=None)
        resp = self.client.get(reverse('pricing'))
        data = {plan['code']: plan for plan in resp.context['plans_data']}
        self.assertEqual(data['pro']['prices']['XOF']['monthly'], '12 000')
        self.assertIsNone(data['pro']['prices']['XOF']['annual'])
        self.assertEqual(data['pro']['prices']['EUR']['monthly'], '18.29')
        self.assertEqual(data['essential']['prices']['EUR']['altAnnual'], 'Soit ~76,22 € / an (50 000 FCFA)')
        self.assertEqual(data['essential']['prices']['USD']['altMonthly'], 'Soit ~$10.00 / mois (6 000 FCFA)')

    def test_pricing_page_without_active_plan(self):
        SubscriptionPlan.objects.update(is_active=False)
        resp = self.client.get(reverse('pricing'))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Aucun plan n'est proposé", resp.content.decode())

    def test_register_page_lists_active_offers_only(self):
        make_plan()
        make_plan(code='cache', name='Caché', is_active=False, order=9)
        content = self.client.get(reverse('register')).content.decode()
        for code in ('essential_monthly', 'essential_annual', 'business_monthly', 'business_annual', 'pro_monthly', 'pro_annual'):
            self.assertIn(f'value="{code}"', content, code)
        self.assertNotIn('caché_', content.lower().replace('caché', 'cache'))
        self.assertNotIn('value="cache_monthly"', content)
        self.assertNotIn('value="test_monthly"', content)
        # Prix affichés avec séparateur de milliers, comme avant
        self.assertIn('6 000 FCFA', content)
        self.assertIn('60 000 FCFA', content)
        self.assertIn('12 000 FCFA', content)
        # Le premier plan proposé est coché par défaut
        self.assertIn('value="essential_monthly" checked', content)

    def _register(self, plan, email):
        # Captcha Turnstile simulé réussi : il est testé à part, ici on teste le choix du plan.
        from unittest.mock import patch
        with override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'), \
                patch('InvoiceApp.views.auth.verify_turnstile', return_value=True):
            resp = self.client.post(reverse('register'), {
                'company_name': 'Nouvelle Société', 'email': email, 'password': 'StrongPassword123!',
                'password_confirm': 'StrongPassword123!', 'default_currency': 'XOF', 'subscription_plan': plan,
            })
        self.assertEqual(resp.status_code, 200, resp.content)
        return Subscription.objects.get(company__username=email)

    def test_registration_with_new_plan(self):
        make_plan()
        self.assertEqual(self._register('pro_annual', 'a@example.com').plan, 'pro_annual')

    def test_registration_normalises_legacy_code(self):
        self.assertEqual(self._register('monthly', 'b@example.com').plan, 'essential_monthly')

    def test_registration_rejects_inactive_or_unknown_plan(self):
        make_plan(code='cache', name='Caché', is_active=False)
        self.assertEqual(self._register('cache_monthly', 'c@example.com').plan, 'essential_monthly')
        self.assertEqual(self._register('nimporte_quoi', 'd@example.com').plan, 'essential_monthly')

    def test_registration_trial_gets_the_chosen_plan_limit(self):
        make_plan(code='mini', name='Mini', max_agents=3, price_monthly=Decimal('3000'), price_annual=None)
        self.assertEqual(self._register('mini_monthly', 'e@example.com').max_agents_allowed, 3)


class SubscriptionPageAndPaymentTests(TestCase):
    def setUp(self):
        make_plan()
        self.company, self.sub = make_company('client', plan='essential_monthly')
        self.client.force_login(self.company)

    def test_subscription_page_lists_new_plan_and_marks_current(self):
        resp = self.client.get(reverse('subscription'))
        self.assertEqual(resp.status_code, 200)
        codes = [plan['code'] for plan in resp.context['plans']]
        self.assertEqual(codes, ['essential_monthly', 'essential_annual', 'business_monthly', 'business_annual', 'pro_monthly', 'pro_annual'])
        self.assertEqual(resp.context['current_plan_code'], 'essential_monthly')
        annual = next(plan for plan in resp.context['plans'] if plan['code'] == 'essential_annual')
        self.assertEqual(annual['badge'], 'Économisez 22 000 FCFA')
        content = resp.content.decode()
        self.assertIn('Plan actuel', content)
        self.assertIn('data-plan="pro_monthly"', content)

    def test_current_plan_marked_for_legacy_subscription_code(self):
        Subscription.objects.filter(pk=self.sub.pk).update(plan='annual')
        resp = self.client.get(reverse('subscription'))
        self.assertEqual(resp.context['current_plan_code'], 'essential_annual')

    def test_retired_plan_still_shown_to_its_current_subscribers(self):
        SubscriptionPlan.objects.filter(code='pro').update(is_active=False)
        Subscription.objects.filter(pk=self.sub.pk).update(plan='pro_monthly')
        codes = [plan['code'] for plan in self.client.get(reverse('subscription')).context['plans']]
        self.assertIn('pro_monthly', codes)
        self.assertNotIn('pro_annual', codes)

    def test_retired_plan_not_shown_to_others(self):
        SubscriptionPlan.objects.filter(code='pro').update(is_active=False)
        codes = [plan['code'] for plan in self.client.get(reverse('subscription')).context['plans']]
        self.assertFalse(any(code.startswith('pro_') for code in codes))

    def _pay(self, plan):
        ok = MagicMock()
        ok.json.return_value = {'statut': True, 'token': 'tok-123', 'url': 'https://pay.example/checkout'}
        with override_settings(MONEYFUSION_API_URL='https://pay.example/api'):
            with patch('InvoiceApp.views.subscription.http_requests.post', return_value=ok) as mocked:
                resp = self.client.post(reverse('initiate_subscription_payment'), {'plan': plan})
        return resp, mocked

    def test_payment_for_new_plan_uses_database_price(self):
        resp, mocked = self._pay('pro_monthly')
        self.assertEqual(resp.status_code, 200, resp.content)
        payment = SubscriptionPayment.objects.get(company=self.company)
        self.assertEqual((payment.plan, payment.amount), ('pro_monthly', Decimal('12000')))
        payload = mocked.call_args.kwargs['json']
        self.assertEqual(payload['totalPrice'], 12000)
        self.assertEqual(payload['article'], [{'Abonnement Pro — Mensuel': 12000}])

    def test_price_change_in_admin_applies_to_next_payment(self):
        SubscriptionPlan.objects.filter(code='pro').update(price_monthly=Decimal('9500'))
        resp, _ = self._pay('pro_monthly')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(SubscriptionPayment.objects.get(company=self.company).amount, Decimal('9500'))

    def test_payment_with_legacy_code_is_stored_with_current_code(self):
        resp, _ = self._pay('annual')
        self.assertEqual(resp.status_code, 200)
        payment = SubscriptionPayment.objects.get(company=self.company)
        self.assertEqual((payment.plan, payment.amount), ('essential_annual', Decimal('50000')))

    def test_payment_rejects_unknown_plan(self):
        resp, mocked = self._pay('inexistant_monthly')
        self.assertEqual(resp.status_code, 400)
        mocked.assert_not_called()

    def test_payment_rejects_inactive_plan_for_other_companies(self):
        SubscriptionPlan.objects.filter(code='pro').update(is_active=False)
        resp, mocked = self._pay('pro_monthly')
        self.assertEqual(resp.status_code, 400)
        self.assertIn("plus proposée", resp.json()['error'])
        mocked.assert_not_called()
        self.assertFalse(SubscriptionPayment.objects.filter(company=self.company).exists())

    def test_payment_allows_renewal_of_own_retired_plan(self):
        SubscriptionPlan.objects.filter(code='pro').update(is_active=False)
        Subscription.objects.filter(pk=self.sub.pk).update(plan='pro_monthly')
        resp, _ = self._pay('pro_monthly')
        self.assertEqual(resp.status_code, 200, resp.content)

    def test_payment_rejects_period_not_offered(self):
        SubscriptionPlan.objects.filter(code='pro').update(price_annual=None)
        resp, _ = self._pay('pro_annual')
        self.assertEqual(resp.status_code, 400)

    def test_successful_payment_switches_plan_and_extends_access(self):
        self._pay('pro_annual')
        payment = SubscriptionPayment.objects.get(company=self.company)
        webhook_body = {'tokenPay': payment.provider_token, 'event': 'payin.session.completed'}
        resp = self.client.post(reverse('moneyfusion_webhook'), webhook_body, content_type='application/json')
        self.assertEqual(resp.status_code, 200)
        sub = Subscription.objects.get(pk=self.sub.pk)
        self.assertEqual(sub.plan, 'pro_annual')
        self.assertEqual(sub.max_agents_allowed, 25)
        self.assertGreater((sub.active_until - timezone.now()).days, 360)
        self.assertEqual(payment.get_plan_display(), 'Pro — Annuel')


class AdminManagementTests(TestCase):
    """Gestion des plans depuis l'administration Django (comme les codes promo)."""

    def setUp(self):
        self.admin_user = User.objects.create_superuser(username='root', password='Password123!', email='root@example.com')
        self.client.force_login(self.admin_user)

    def _form(self, **overrides):
        data = {
            'name': 'Premium', 'code': 'premium', 'badge': 'Le plus complet', 'target': 'Grandes équipes',
            'price_monthly': '15000', 'price_annual': '140000', 'max_agents': '50', 'agents_label': '',
            'features': '**50 vendeurs**\nSupport 24/7', 'is_active': 'on', 'is_featured': 'on', 'order': '5',
            '_save': 'Enregistrer',
        }
        data.update(overrides)
        return {key: value for key, value in data.items() if value is not None}

    def test_changelist_and_add_form_load(self):
        self.assertEqual(self.client.get(reverse('admin:InvoiceApp_subscriptionplan_changelist')).status_code, 200)
        self.assertEqual(self.client.get(reverse('admin:InvoiceApp_subscriptionplan_add')).status_code, 200)

    def test_add_plan_from_admin_makes_it_purchasable_everywhere(self):
        resp = self.client.post(reverse('admin:InvoiceApp_subscriptionplan_add'), self._form())
        self.assertEqual(resp.status_code, 302, getattr(resp, 'context', None) and resp.context['adminform'].form.errors)
        plan = SubscriptionPlan.objects.get(code='premium')
        self.assertEqual((plan.price_monthly, plan.price_annual, plan.max_agents), (Decimal('15000'), Decimal('140000'), 50))
        self.client.logout()
        self.assertIn('Plan Premium', self.client.get(reverse('pricing')).content.decode())
        self.assertIn('value="premium_annual"', self.client.get(reverse('register')).content.decode())

    def test_add_plan_requires_a_price(self):
        resp = self.client.post(reverse('admin:InvoiceApp_subscriptionplan_add'), self._form(price_monthly='', price_annual=''))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(SubscriptionPlan.objects.filter(code='premium').exists())

    def test_add_plan_rejects_underscore_in_code(self):
        resp = self.client.post(reverse('admin:InvoiceApp_subscriptionplan_add'), self._form(code='pre_mium'))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(SubscriptionPlan.objects.filter(name='Premium').exists())

    def test_add_plan_without_seller_limit_is_unlimited(self):
        self.client.post(reverse('admin:InvoiceApp_subscriptionplan_add'), self._form(max_agents=''))
        self.assertIsNone(SubscriptionPlan.objects.get(code='premium').max_agents)

    def test_code_is_read_only_after_creation(self):
        plan = make_plan()
        url = reverse('admin:InvoiceApp_subscriptionplan_change', args=[plan.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, self._form(code='autre', name='Pro Renommé'))
        plan.refresh_from_db()
        self.assertEqual(plan.code, 'pro')
        self.assertEqual(plan.name, 'Pro Renommé')

    def test_deactivating_a_plan_hides_it_but_keeps_subscribers(self):
        make_plan()
        company, sub = make_company('abonne', plan='pro_monthly')
        plan = SubscriptionPlan.objects.get(code='pro')
        self.client.post(reverse('admin:InvoiceApp_subscriptionplan_change', args=[plan.pk]), self._form(code='pro', name='Pro', max_agents='25', is_active=None))
        plan.refresh_from_db()
        self.assertFalse(plan.is_active)
        self.assertEqual(Subscription.objects.get(pk=sub.pk).get_plan_display(), 'Pro — Mensuel')
        self.assertEqual(Subscription.objects.get(pk=sub.pk).max_agents_allowed, 25)
        self.client.logout()
        self.assertNotIn('Plan Pro', self.client.get(reverse('pricing')).content.decode())

    def test_plan_in_use_cannot_be_deleted(self):
        make_plan()
        make_company('abonne', plan='pro_annual')
        plan = SubscriptionPlan.objects.get(code='pro')
        url = reverse('admin:InvoiceApp_subscriptionplan_delete', args=[plan.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.post(url, {'post': 'yes'})
        self.assertTrue(SubscriptionPlan.objects.filter(code='pro').exists())

    def test_plan_with_only_payments_cannot_be_deleted(self):
        make_plan()
        company, _ = make_company('abonne', plan='essential_monthly')
        SubscriptionPayment.objects.create(company=company, plan='pro_monthly', amount=12000, transaction_id='SUB-1')
        plan = SubscriptionPlan.objects.get(code='pro')
        self.assertEqual(self.client.get(reverse('admin:InvoiceApp_subscriptionplan_delete', args=[plan.pk])).status_code, 403)

    def test_unused_plan_can_be_deleted(self):
        plan = make_plan(code='jamais-vendu', name='Jamais vendu')
        url = reverse('admin:InvoiceApp_subscriptionplan_delete', args=[plan.pk])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(url, {'post': 'yes'})
        self.assertFalse(SubscriptionPlan.objects.filter(code='jamais-vendu').exists())

    def test_legacy_alias_counts_as_usage_of_default_plan(self):
        make_company('ancien', plan='monthly')
        self.assertGreaterEqual(SubscriptionPlan.objects.get(code='essential').subscribers_count, 1)
        essential = SubscriptionPlan.objects.get(code='essential')
        self.assertEqual(self.client.get(reverse('admin:InvoiceApp_subscriptionplan_delete', args=[essential.pk])).status_code, 403)

    def test_existing_subscription_admin_still_works(self):
        make_company('x', plan='essential_monthly')
        self.assertEqual(self.client.get(reverse('admin:InvoiceApp_subscription_changelist')).status_code, 200)
        self.assertEqual(self.client.get(reverse('admin:InvoiceApp_subscriptionpayment_changelist')).status_code, 200)
