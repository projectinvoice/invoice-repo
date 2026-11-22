"""
Tests de la page « Plans (Admin) » (/admin-tools/plans/) : même réservation au staff, même style
et mêmes conditions que la page des codes promo.
"""
import re
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Subscription, SubscriptionPayment, SubscriptionPlan, TRIAL_DURATION_DAYS

User = get_user_model()


def make_user(username, is_staff=False, plan='essential_monthly', expired=False):
    user = User.objects.create_user(
        username=username, password='Password123!', company_name=f'Société {username}',
        default_currency='XOF', is_active=True, is_staff=is_staff,
    )
    trial_end = timezone.now() - timezone.timedelta(days=1) if expired else timezone.now() + timezone.timedelta(days=TRIAL_DURATION_DAYS)
    Subscription.objects.create(company=user, plan=plan, trial_end_date=trial_end)
    return user


def plan_form(**overrides):
    data = {
        'name': 'Pro', 'code': '', 'price_monthly': '12000', 'price_annual': '100000', 'max_agents': '25',
        'order': '3', 'badge': '', 'agents_label': '', 'target': 'Pour les équipes qui grandissent.',
        'features': '**25 vendeurs** inclus\nSupport dédié', 'is_active': 'on',
    }
    data.update(overrides)
    return {key: value for key, value in data.items() if value is not None}


class AccessRulesTests(TestCase):
    """Mêmes conditions que les codes promo : réservé aux comptes staff."""

    def setUp(self):
        self.staff = make_user('admin', is_staff=True)
        self.regular = make_user('client')
        self.plan = SubscriptionPlan.objects.get(code='essential')
        self.endpoints = [
            ('get', reverse('plans_admin'), {}),
            ('post', reverse('save_plan'), plan_form()),
            ('post', reverse('toggle_plan', args=[self.plan.id]), {}),
            ('post', reverse('delete_plan', args=[self.plan.id]), {}),
        ]

    def test_anonymous_is_redirected(self):
        for method, url, data in self.endpoints:
            resp = getattr(self.client, method)(url, data)
            self.assertEqual(resp.status_code, 302, url)
            self.assertIn('login', resp['Location'], url)

    def test_regular_company_is_redirected_and_nothing_changes(self):
        self.client.force_login(self.regular)
        for method, url, data in self.endpoints:
            resp = getattr(self.client, method)(url, data)
            self.assertEqual(resp.status_code, 302, url)
        self.assertFalse(SubscriptionPlan.objects.filter(name='Pro').exists())
        self.assertTrue(SubscriptionPlan.objects.get(code='essential').is_active)
        self.assertTrue(SubscriptionPlan.objects.filter(code='essential').exists())

    def test_staff_sees_page_with_existing_plans(self):
        self.client.force_login(self.staff)
        resp = self.client.get(reverse('plans_admin'))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'plans_admin.html')
        content = resp.content.decode()
        self.assertIn('Gestion des plans d', content)
        for text in ('Essentiel', 'Business', 'Test temporaire', '6 000 FCFA', '60 000 FCFA', 'Illimité'):
            self.assertIn(text, content)

    def test_only_get_is_accepted_on_the_page_and_only_post_on_actions(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(reverse('plans_admin')).status_code, 405)
        self.assertEqual(self.client.get(reverse('save_plan')).status_code, 405)
        self.assertEqual(self.client.get(reverse('toggle_plan', args=[self.plan.id])).status_code, 405)
        self.assertEqual(self.client.get(reverse('delete_plan', args=[self.plan.id])).status_code, 405)

    def test_staff_with_expired_subscription_can_still_manage_plans(self):
        """Comme /admin-tools/promo-codes/ : le préfixe /admin-tools/ reste accessible même si l'accès est expiré."""
        expired_staff = make_user('expire', is_staff=True, expired=True)
        self.client.force_login(expired_staff)
        self.assertEqual(self.client.get(reverse('promo_codes_admin')).status_code, 200)
        self.assertEqual(self.client.get(reverse('plans_admin')).status_code, 200)


class SidebarTests(TestCase):
    def _sidebar(self, user):
        self.client.force_login(user)
        return self.client.get(reverse('subscription')).content.decode()

    def test_staff_sees_both_admin_links(self):
        content = self._sidebar(make_user('admin', is_staff=True))
        self.assertIn('Codes Promo (Admin)', content)
        self.assertIn('Plans (Admin)', content)
        self.assertIn(reverse('plans_admin'), content)

    def test_regular_company_sees_neither_admin_link(self):
        content = self._sidebar(make_user('client'))
        self.assertNotIn('Codes Promo (Admin)', content)
        self.assertNotIn('Plans (Admin)', content)
        self.assertNotIn('/admin-tools/plans/', content)

    def test_plans_link_is_highlighted_on_its_own_page(self):
        self.client.force_login(make_user('admin', is_staff=True))
        content = self.client.get(reverse('plans_admin')).content.decode()
        match = re.search(r'<a href="/admin-tools/plans/" class="nav-item ([^"]*)"', content)
        self.assertIsNotNone(match)
        self.assertIn('active', match.group(1))
        promo = re.search(r'<a href="/admin-tools/promo-codes/" class="nav-item ([^"]*)"', content)
        self.assertNotIn('active', promo.group(1))


class StyleParityTests(TestCase):
    """La page des plans réutilise exactement le même habillage que celle des codes promo."""

    def setUp(self):
        self.client.force_login(make_user('admin', is_staff=True))
        self.promo = self.client.get(reverse('promo_codes_admin')).content.decode()
        self.plans = self.client.get(reverse('plans_admin')).content.decode()

    def test_same_stylesheets_and_scripts(self):
        pattern = r'(?:href|src)="(/static/InvoiceApp/(?:css|js)/[^"]+)"'
        self.assertEqual(sorted(re.findall(pattern, self.promo)), sorted(re.findall(pattern, self.plans)))

    def test_same_layout_components(self):
        for component in ('class="main"', 'class="topbar"', 'class="topbar-title"', 'class="topbar-sub"', 'class="topbar-actions"',
                          'class="content"', 'class="form-card"', 'class="section-title"', 'class="table-card"',
                          'class="form-grid"', 'class="btn btn-ghost">&larr; Tableau de bord', 'class="message"'):
            self.assertIn(component, self.promo, f"(référence) {component}")
            self.assertIn(component, self.plans, component)

    def test_same_local_style_rules_as_promo_page(self):
        """Les règles CSS locales de la page des codes promo sont reprises à l'identique."""
        def rules(html):
            css = re.search(r'<style>(.*?)</style>', html, re.S).group(1)
            return {selector.strip(): body.strip() for selector, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css)}
        promo_rules, plans_rules = rules(self.promo), rules(self.plans)
        shared = [s for s in promo_rules if s in plans_rules]
        self.assertGreaterEqual(len(shared), 10)
        for selector in shared:
            self.assertEqual(promo_rules[selector], plans_rules[selector], selector)

    def test_empty_state_matches_promo_page(self):
        SubscriptionPlan.objects.all().delete()
        empty_plans = self.client.get(reverse('plans_admin')).content.decode()
        self.assertIn('<div class="empty-state">Aucun plan d\'abonnement enregistré</div>', empty_plans)
        self.assertIn('<div class="empty-state">Aucun code promo enregistré</div>', self.promo)

    def test_page_includes_csrf_token_and_posts_to_save_endpoint(self):
        self.assertIn('csrfmiddlewaretoken', self.plans)
        self.assertIn(reverse('save_plan'), self.plans)


class CreatePlanTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user('admin', is_staff=True))
        self.url = reverse('save_plan')

    def test_create_plan_with_auto_code(self):
        resp = self.client.post(self.url, plan_form())
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()
        self.assertTrue(data['success'] and data['created'])
        self.assertEqual(data['code'], 'pro')
        plan = SubscriptionPlan.objects.get(code='pro')
        self.assertEqual((plan.name, plan.price_monthly, plan.price_annual, plan.max_agents, plan.order),
                         ('Pro', Decimal('12000'), Decimal('100000'), 25, 3))
        self.assertTrue(plan.is_active)
        self.assertFalse(plan.is_featured)

    def test_new_plan_is_immediately_visible_and_purchasable(self):
        self.client.post(self.url, plan_form(is_featured='on', badge='Populaire'))
        self.client.logout()
        pricing = self.client.get(reverse('pricing')).content.decode()
        self.assertIn('Plan Pro', pricing)
        self.assertIn('Populaire', pricing)
        self.assertIn('value="pro_annual"', self.client.get(reverse('register')).content.decode())

    def test_auto_code_gets_a_suffix_when_taken(self):
        self.client.post(self.url, plan_form())
        resp = self.client.post(self.url, plan_form(name='Pro'))
        self.assertEqual(resp.json()['code'], 'pro-2')

    def test_auto_code_from_accents_and_spaces(self):
        resp = self.client.post(self.url, plan_form(name='Équipe Élargie'))
        self.assertEqual(resp.json()['code'], 'equipe-elargie')

    def test_custom_code_is_lowercased_and_used(self):
        resp = self.client.post(self.url, plan_form(code='GOLD'))
        self.assertEqual(resp.json()['code'], 'gold')

    def test_validation_errors(self):
        cases = [
            (dict(name=''), "nom du plan est obligatoire"),
            (dict(price_monthly='', price_annual=''), "au moins un prix"),
            (dict(price_monthly='abc'), "prix mensuel doit être un nombre entier"),
            (dict(price_monthly='0'), "prix mensuel doit être supérieur ou égal à 1"),
            (dict(price_annual='-5'), "prix annuel doit être supérieur ou égal à 1"),
            (dict(max_agents='0'), "vendeurs doit être supérieur ou égal à 1"),
            (dict(order='-1'), "ordre d'affichage doit être supérieur ou égal à 0"),
            (dict(code='pro_plus'), "minuscules"),
            (dict(code='Pro Plus'), "minuscules"),
            (dict(code='essential'), "existe déjà"),
        ]
        for overrides, expected in cases:
            resp = self.client.post(self.url, plan_form(**overrides))
            self.assertEqual(resp.status_code, 400, overrides)
            self.assertFalse(resp.json()['success'], overrides)
            self.assertIn(expected, resp.json()['error'], overrides)
        self.assertFalse(SubscriptionPlan.objects.filter(name='Pro').exists())

    def test_empty_seller_limit_means_unlimited(self):
        self.client.post(self.url, plan_form(max_agents=''))
        self.assertIsNone(SubscriptionPlan.objects.get(code='pro').max_agents)

    def test_single_period_plan(self):
        self.client.post(self.url, plan_form(price_annual=''))
        plan = SubscriptionPlan.objects.get(code='pro')
        self.assertEqual(plan.periods, ['monthly'])

    def test_unchecked_boxes_are_false(self):
        self.client.post(self.url, plan_form(is_active=None))
        self.assertFalse(SubscriptionPlan.objects.get(code='pro').is_active)


class EditTogglePlanTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user('admin', is_staff=True))
        self.url = reverse('save_plan')
        self.client.post(self.url, plan_form())
        self.plan = SubscriptionPlan.objects.get(code='pro')

    def test_edit_updates_fields_but_never_the_code(self):
        resp = self.client.post(self.url, plan_form(plan_id=str(self.plan.id), name='Pro Max', code='autre',
                                                    price_monthly='15000', is_featured='on'))
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertFalse(resp.json()['created'])
        self.plan.refresh_from_db()
        self.assertEqual((self.plan.code, self.plan.name, self.plan.price_monthly, self.plan.is_featured),
                         ('pro', 'Pro Max', Decimal('15000'), True))
        self.assertEqual(SubscriptionPlan.objects.filter(code='autre').count(), 0)

    def test_edit_price_applies_to_next_purchase(self):
        from .models import get_offer
        self.client.post(self.url, plan_form(plan_id=str(self.plan.id), price_monthly='9500'))
        self.assertEqual(get_offer('pro_monthly').price, Decimal('9500'))

    def test_edit_unknown_plan(self):
        resp = self.client.post(self.url, plan_form(plan_id='99999'))
        self.assertEqual(resp.status_code, 404)
        resp = self.client.post(self.url, plan_form(plan_id='abc'))
        self.assertEqual(resp.status_code, 404)

    def test_edit_validation_keeps_plan_untouched(self):
        resp = self.client.post(self.url, plan_form(plan_id=str(self.plan.id), price_monthly='', price_annual=''))
        self.assertEqual(resp.status_code, 400)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.price_monthly, Decimal('12000'))

    def test_toggle_flips_activation_and_hides_plan(self):
        url = reverse('toggle_plan', args=[self.plan.id])
        resp = self.client.post(url)
        self.assertEqual(resp.json(), {'success': True, 'is_active': False})
        self.assertNotIn('Plan Pro', self.client.get(reverse('pricing')).content.decode())
        self.assertEqual(self.client.post(url).json(), {'success': True, 'is_active': True})
        self.assertIn('Plan Pro', self.client.get(reverse('pricing')).content.decode())

    def test_toggle_unknown_plan(self):
        self.assertEqual(self.client.post(reverse('toggle_plan', args=[99999])).status_code, 404)

    def test_page_prefills_data_for_editing(self):
        resp = self.client.get(reverse('plans_admin'))
        data = {plan['code']: plan for plan in resp.context['plans_data']}
        self.assertEqual(data['pro']['price_monthly'], 12000)
        self.assertEqual(data['pro']['features'], '**25 vendeurs** inclus\nSupport dédié')
        self.assertIsNone(data['business']['max_agents'])


class DeletePlanTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user('admin', is_staff=True))

    def test_unused_plan_can_be_deleted(self):
        self.client.post(reverse('save_plan'), plan_form())
        plan = SubscriptionPlan.objects.get(code='pro')
        resp = self.client.post(reverse('delete_plan', args=[plan.id]))
        self.assertEqual(resp.json(), {'success': True})
        self.assertFalse(SubscriptionPlan.objects.filter(code='pro').exists())

    def test_plan_with_subscribers_cannot_be_deleted(self):
        plan = SubscriptionPlan.objects.get(code='business')
        make_user('abonne', plan='business_monthly')
        resp = self.client.post(reverse('delete_plan', args=[plan.id]))
        self.assertEqual(resp.status_code, 400)
        self.assertIn('désactivez-le plutôt', resp.json()['error'])
        self.assertTrue(SubscriptionPlan.objects.filter(code='business').exists())

    def test_plan_with_only_payments_cannot_be_deleted(self):
        self.client.post(reverse('save_plan'), plan_form())
        plan = SubscriptionPlan.objects.get(code='pro')
        company = make_user('payeur')
        SubscriptionPayment.objects.create(company=company, plan='pro_annual', amount=100000, transaction_id='SUB-9')
        self.assertEqual(self.client.post(reverse('delete_plan', args=[plan.id])).status_code, 400)

    def test_delete_button_only_shown_for_unused_plans(self):
        make_user('abonne', plan='business_monthly')
        self.client.post(reverse('save_plan'), plan_form())
        content = self.client.get(reverse('plans_admin')).content.decode()
        used = SubscriptionPlan.objects.get(code='business')
        unused = SubscriptionPlan.objects.get(code='pro')
        self.assertNotIn(f'delete-btn" data-plan-id="{used.id}"', content)
        self.assertIn(f'delete-btn" data-plan-id="{unused.id}"', content)

    def test_delete_unknown_plan(self):
        self.assertEqual(self.client.post(reverse('delete_plan', args=[99999])).status_code, 404)
