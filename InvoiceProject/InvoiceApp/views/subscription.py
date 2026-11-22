"""
Abonnement et paiement (MoneyFusion) + codes promo.
"""
import logging

from ._common import *  # noqa: F401,F403

logger = logging.getLogger(__name__)


def _moneyfusion_configured():
    return bool(settings.MONEYFUSION_API_URL)


@require_http_methods(["GET"])
@login_required
def subscription_page(request):
    """Page dédiée à l'abonnement : statut de l'essai/abonnement + paiement MoneyFusion."""
    subscription = getattr(request.user, 'subscription', None)
    recent_payments = SubscriptionPayment.objects.filter(company=request.user)[:10]
    promo_redemptions = PromoCodeRedemption.objects.filter(company=request.user).select_related('promo_code')
    current_agents_count = request.user.agents.count()

    # Formules proposées : celles des plans actifs (gérés dans l'admin). Si l'entreprise est abonnée
    # à un plan désormais désactivé, elle garde la possibilité de le renouveler.
    offers = list_offers(only_active=True)
    current_offer = subscription.offer if subscription else None
    if current_offer and all(offer.code != current_offer.code for offer in offers):
        offers.append(current_offer)

    plans = []
    for offer in offers:
        savings = offer.savings
        plans.append({
            'code': offer.code,
            'plan_name': offer.plan.name,
            'period': offer.period,
            'period_label': offer.period_label,
            'label': offer.label,
            'price': offer.price,
            'agents_limit': offer.plan.agents_text,
            'badge': f"Économisez {int(savings):,} FCFA".replace(",", " ") if savings else "",
            'is_popular': offer.plan.is_featured and offer.period == 'annual',
            'is_retired': not offer.is_purchasable,
        })

    context = {
        'subscription': subscription,
        'current_plan_code': canonical_plan_code(subscription.plan) if subscription else '',
        'current_agents_count': current_agents_count,
        'plans': plans,
        'recent_payments': recent_payments,
        'promo_redemptions': promo_redemptions,
        'moneyfusion_configured': _moneyfusion_configured(),
    }
    return render(request, 'subscription.html', context)


@require_http_methods(["POST"])
@login_required
def apply_promo_code(request):
    """Applique un code promo saisi par l'entreprise depuis la page d'abonnement."""
    code = request.POST.get("code", "")
    success, message = redeem_promo_code(request.user, code)
    if success:
        return JsonResponse({"success": True, "message": message})
    return JsonResponse({"success": False, "error": message}, status=400)


@require_http_methods(["GET"])
@staff_member_required
def promo_codes_admin(request):
    """Liste des codes promo + formulaire de génération rapide (réservé au staff)."""
    codes = PromoCode.objects.all().prefetch_related('redemptions')
    return render(request, 'promo_codes_admin.html', {'codes': codes})


@require_http_methods(["POST"])
@staff_member_required
def create_promo_code(request):
    """Génère un nouveau code promo avec la durée choisie."""
    try:
        duration_days = int(request.POST.get("duration_days", "0"))
    except (TypeError, ValueError):
        duration_days = 0
    if duration_days <= 0:
        return JsonResponse({"success": False, "error": "La durée doit être un nombre de jours positif."}, status=400)

    note = request.POST.get("note", "").strip()[:255]
    custom_code = request.POST.get("code", "").strip().upper()

    max_redemptions_raw = request.POST.get("max_redemptions", "").strip()
    max_redemptions = None
    if max_redemptions_raw:
        try:
            max_redemptions = int(max_redemptions_raw)
            if max_redemptions <= 0:
                max_redemptions = None
        except ValueError:
            max_redemptions = None

    valid_until_raw = request.POST.get("valid_until", "").strip()
    valid_until = None
    if valid_until_raw:
        # Format attendu depuis <input type="date"> : YYYY-MM-DD
        try:
            from datetime import datetime
            valid_until = timezone.make_aware(datetime.strptime(valid_until_raw, "%Y-%m-%d"))
        except ValueError:
            valid_until = None

    kwargs = {
        'duration_days': duration_days,
        'note': note,
        'max_redemptions': max_redemptions,
        'valid_until': valid_until,
    }
    if custom_code:
        if PromoCode.objects.filter(code__iexact=custom_code).exists():
            return JsonResponse({"success": False, "error": "Ce code existe déjà."}, status=400)
        kwargs['code'] = custom_code

    promo = PromoCode.objects.create(**kwargs)
    return JsonResponse({"success": True, "code": promo.code, "id": promo.id})


@require_http_methods(["POST"])
@staff_member_required
def toggle_promo_code(request, promo_id):
    """Active/désactive un code promo (bascule)."""
    try:
        promo = PromoCode.objects.get(id=promo_id)
    except PromoCode.DoesNotExist:
        return JsonResponse({"success": False, "error": "Code promo introuvable."}, status=404)
    promo.is_active = not promo.is_active
    promo.save(update_fields=['is_active'])
    return JsonResponse({"success": True, "is_active": promo.is_active})


def _plan_to_dict(plan):
    """Représentation d'un plan pour pré-remplir le formulaire de modification."""
    return {
        'id': plan.id, 'code': plan.code, 'name': plan.name, 'badge': plan.badge, 'target': plan.target,
        'max_agents': plan.max_agents, 'agents_label': plan.agents_label,
        'price_monthly': int(plan.price_monthly) if plan.price_monthly is not None else None,
        'price_annual': int(plan.price_annual) if plan.price_annual is not None else None,
        'features': plan.features, 'is_featured': plan.is_featured, 'order': plan.order, 'is_active': plan.is_active,
    }


def _parse_whole_number(raw, label, minimum):
    """Nombre entier saisi dans le formulaire ; None si le champ est vide. Lève ValueError (message en français)."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError:
        raise ValueError(f"{label} doit être un nombre entier.")
    if value < minimum:
        raise ValueError(f"{label} doit être supérieur ou égal à {minimum}.")
    return value


@require_http_methods(["GET"])
@staff_member_required
def plans_admin(request):
    """Liste des plans d'abonnement + formulaire d'ajout / modification (réservé au staff)."""
    plans = list(SubscriptionPlan.objects.all())
    rows = [{'plan': plan, 'subscribers': plan.subscribers_count} for plan in plans]
    return render(request, 'plans_admin.html', {
        'rows': rows,
        'plans_data': [_plan_to_dict(plan) for plan in plans],
    })


@require_http_methods(["POST"])
@staff_member_required
def save_plan(request):
    """Crée un plan (sans plan_id) ou modifie un plan existant (avec plan_id). Le code d'un plan existant ne change pas."""
    from django.utils.text import slugify
    from ..models import plan_code_validator

    plan = None
    plan_id_raw = request.POST.get("plan_id", "").strip()
    if plan_id_raw:
        try:
            plan = SubscriptionPlan.objects.get(id=int(plan_id_raw))
        except (ValueError, SubscriptionPlan.DoesNotExist):
            return JsonResponse({"success": False, "error": "Plan introuvable."}, status=404)

    name = request.POST.get("name", "").strip()[:60]
    if not name:
        return JsonResponse({"success": False, "error": "Le nom du plan est obligatoire."}, status=400)

    try:
        price_monthly = _parse_whole_number(request.POST.get("price_monthly"), "Le prix mensuel", 1)
        price_annual = _parse_whole_number(request.POST.get("price_annual"), "Le prix annuel", 1)
        max_agents = _parse_whole_number(request.POST.get("max_agents"), "Le nombre maximal de vendeurs", 1)
        order = _parse_whole_number(request.POST.get("order"), "L'ordre d'affichage", 0) or 0
    except ValueError as exc:
        return JsonResponse({"success": False, "error": str(exc)}, status=400)
    if price_monthly is None and price_annual is None:
        return JsonResponse({"success": False, "error": "Renseignez au moins un prix (mensuel et/ou annuel)."}, status=400)

    created = plan is None
    if created:
        code = request.POST.get("code", "").strip().lower()
        if code:
            try:
                plan_code_validator(code)
            except ValidationError as exc:
                return JsonResponse({"success": False, "error": " ".join(exc.messages)}, status=400)
            if SubscriptionPlan.objects.filter(code=code).exists():
                return JsonResponse({"success": False, "error": "Ce code existe déjà."}, status=400)
        else:
            base = slugify(name)[:16] or "plan"
            code, suffix = base, 2
            while SubscriptionPlan.objects.filter(code=code).exists():
                code, suffix = f"{base}-{suffix}", suffix + 1
        plan = SubscriptionPlan(code=code)

    plan.name = name
    plan.badge = request.POST.get("badge", "").strip()[:60]
    plan.target = request.POST.get("target", "").strip()
    plan.agents_label = request.POST.get("agents_label", "").strip()[:80]
    plan.features = request.POST.get("features", "").strip()
    plan.price_monthly = price_monthly
    plan.price_annual = price_annual
    plan.max_agents = max_agents
    plan.order = order
    plan.is_active = request.POST.get("is_active") == "on"
    plan.is_featured = request.POST.get("is_featured") == "on"
    plan.save()
    return JsonResponse({"success": True, "id": plan.id, "name": plan.name, "code": plan.code, "created": created})


@require_http_methods(["POST"])
@staff_member_required
def toggle_plan(request, plan_id):
    """Active/désactive un plan (bascule). Un plan désactivé n'est plus proposé ; ses abonnés le conservent."""
    try:
        plan = SubscriptionPlan.objects.get(id=plan_id)
    except SubscriptionPlan.DoesNotExist:
        return JsonResponse({"success": False, "error": "Plan introuvable."}, status=404)
    plan.is_active = not plan.is_active
    plan.save(update_fields=['is_active', 'updated_at'])
    return JsonResponse({"success": True, "is_active": plan.is_active})


@require_http_methods(["POST"])
@staff_member_required
def delete_plan(request, plan_id):
    """Supprime un plan jamais utilisé. S'il a des abonnés ou des paiements, il faut le désactiver."""
    try:
        plan = SubscriptionPlan.objects.get(id=plan_id)
    except SubscriptionPlan.DoesNotExist:
        return JsonResponse({"success": False, "error": "Plan introuvable."}, status=404)
    used = plan.subscribers_count
    if used:
        return JsonResponse({
            "success": False,
            "error": f"Ce plan est utilisé par {used} abonnement(s) ou paiement(s) : désactivez-le plutôt "
                     f"(il ne sera plus proposé, mais les entreprises abonnées le conservent).",
        }, status=400)
    plan.delete()
    return JsonResponse({"success": True})


@require_http_methods(["POST"])
@login_required
def initiate_subscription_payment(request):
    """Crée une transaction MoneyFusion pour le plan choisi et renvoie l'URL de paiement
    vers laquelle le navigateur doit être redirigé (intégration par redirection)."""
    if not _moneyfusion_configured():
        return JsonResponse({
            "success": False,
            "error": "Le paiement en ligne n'est pas encore configuré. Contactez l'administrateur.",
        }, status=503)

    offer = get_offer(request.POST.get("plan"))
    if offer is None:
        return JsonResponse({"success": False, "error": "Plan invalide"}, status=400)
    plan = offer.code  # code actuel (les anciens codes monthly/annual sont convertis)

    subscription, _ = Subscription.objects.get_or_create(
        company=request.user,
        defaults={'plan': plan, 'trial_end_date': timezone.now() + timezone.timedelta(days=TRIAL_DURATION_DAYS)},
    )

    # Un plan désactivé n'est plus vendu, sauf à l'entreprise qui y est déjà abonnée (renouvellement).
    if not offer.is_purchasable and canonical_plan_code(subscription.plan) != plan:
        return JsonResponse({"success": False, "error": "Cette formule n'est plus proposée."}, status=400)

    amount = int(offer.price)
    transaction_id = f"SUB-{request.user.id}-{uuid.uuid4().hex[:12]}"

    payment = SubscriptionPayment.objects.create(
        company=request.user,
        plan=plan,
        amount=amount,
        transaction_id=transaction_id,
        status='pending',
    )

    user = request.user
    plan_label = offer.label

    payload = {
        "totalPrice": amount,
        "article": [{f"Abonnement {plan_label}": amount}],
        "numeroSend": (user.phone or "0000000000").replace(" ", ""),
        "nomclient": user.company_name or user.email or "Client",
        "personal_Info": [{"userId": str(user.id), "orderId": transaction_id}],
        "return_url": settings.SITE_BASE_URL.rstrip('/') + reverse('moneyfusion_return'),
        "webhook_url": settings.SITE_BASE_URL.rstrip('/') + reverse('moneyfusion_webhook'),
    }

    try:
        response = http_requests.post(settings.MONEYFUSION_API_URL, json=payload, timeout=20)
        data = response.json()
    except (http_requests.RequestException, ValueError):
        payment.status = 'failed'
        payment.save(update_fields=['status', 'updated_at'])
        return JsonResponse({"success": False, "error": "Impossible de contacter MoneyFusion. Réessayez."}, status=502)

    if not data.get("statut"):
        payment.status = 'failed'
        payment.save(update_fields=['status', 'updated_at'])
        return JsonResponse({"success": False, "error": data.get("message") or "Échec de l'initialisation du paiement."}, status=400)

    provider_token = data.get("token", "")
    payment.provider_token = provider_token
    payment.save(update_fields=['provider_token', 'updated_at'])

    payment_url = data.get("url")
    return JsonResponse({"success": True, "payment_url": payment_url, "transaction_id": transaction_id})


def _verify_and_apply_payment(payment):
    """Vérifie une transaction auprès de MoneyFusion et applique le résultat (idempotent).
    `payment` est déjà chargé (SubscriptionPayment) — évite une seconde requête en base."""
    if payment is None or payment.status == 'success' or not payment.provider_token:
        return payment  # rien à faire (déjà traité, ou pas encore de token MoneyFusion)

    status_url = settings.MONEYFUSION_STATUS_CHECK_TEMPLATE.format(token=payment.provider_token)
    try:
        response = http_requests.get(status_url, timeout=20)
        response.raise_for_status()
        data = response.json()
    except (http_requests.RequestException, ValueError) as exc:
        logger.error(
            "Échec de la vérification MoneyFusion pour le paiement %s (token=%s) via %s : %s",
            payment.transaction_id, payment.provider_token, status_url, exc,
        )
        return payment

    result = data.get("data", {})
    provider_status = result.get("statut")  # "paid" | "pending" | "failed" | "no paid"
    payment.payment_method = result.get("moyen", "") or payment.payment_method
    payment.operator_id = result.get("numeroTransaction", "") or payment.operator_id

    if provider_status == "paid":
        payment.status = 'success'
        payment.save(update_fields=['status', 'payment_method', 'operator_id', 'updated_at'])
        subscription, _ = Subscription.objects.get_or_create(
            company=payment.company,
            defaults={'plan': payment.plan},
        )
        subscription.plan = payment.plan
        subscription.extend_after_payment()
    elif provider_status in ("failed", "no paid"):
        payment.status = 'failed'
        payment.save(update_fields=['status', 'payment_method', 'operator_id', 'updated_at'])
    else:
        payment.save(update_fields=['payment_method', 'operator_id', 'updated_at'])

    return payment


@csrf_exempt
@require_http_methods(["POST"])
def moneyfusion_webhook(request):
    """Webhook appelé par les serveurs de MoneyFusion (webhook_url fourni à l'initialisation)
    à chaque changement de statut."""
    try:
        body = json.loads(request.body.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        body = request.POST

    provider_token = body.get("tokenPay") or body.get("token")
    event = body.get("event")
    raw_status = body.get("statut")

    payment = None
    if provider_token:
        payment = SubscriptionPayment.objects.select_related('company', 'company__subscription').filter(
            provider_token=provider_token
        ).first()

    # Si non trouvé par token, chercher par orderId dans personal_Info
    if payment is None and isinstance(body.get("personal_Info"), list) and body["personal_Info"]:
        order_id = body["personal_Info"][0].get("orderId")
        if order_id:
            payment = SubscriptionPayment.objects.select_related('company', 'company__subscription').filter(
                transaction_id=order_id
            ).first()

    if payment is None:
        return HttpResponse("Transaction inconnue", status=404)

    # Associer le token s'il manquait
    if provider_token and not payment.provider_token:
        payment.provider_token = provider_token
        payment.save(update_fields=['provider_token', 'updated_at'])

    # Si le webhook notifie explicitement le succès
    if event == "payin.session.completed" or raw_status == "paid":
        payment.status = 'success'
        if body.get("numeroTransaction"):
            payment.operator_id = body.get("numeroTransaction")
        if body.get("moyen"):
            payment.payment_method = body.get("moyen")
        payment.save(update_fields=['status', 'payment_method', 'operator_id', 'updated_at'])
        subscription, _ = Subscription.objects.get_or_create(
            company=payment.company,
            defaults={'plan': payment.plan, 'trial_end_date': timezone.now()},
        )
        subscription.plan = payment.plan
        subscription.extend_after_payment()
        return HttpResponse("OK")
    elif event == "payin.session.cancelled" or raw_status in ("failure", "failed", "no paid"):
        payment.status = 'failed'
        payment.save(update_fields=['status', 'updated_at'])
        return HttpResponse("OK")

    # Sinon revérifier via l'API MoneyFusion
    _verify_and_apply_payment(payment)
    return HttpResponse("OK")


@require_http_methods(["GET", "POST"])
@login_required
def moneyfusion_return(request):
    """Page où le client est redirigé après avoir payé (return_url — MoneyFusion y ajoute ?token=... ou ?tokenPay=...)."""
    provider_token = (
        request.GET.get("token")
        or request.GET.get("tokenPay")
        or request.POST.get("token")
        or request.POST.get("tokenPay")
    )

    payment = None
    if provider_token:
        payment = SubscriptionPayment.objects.select_related('company', 'company__subscription').filter(
            company=request.user, provider_token=provider_token
        ).first()
    if payment is None:
        payment = SubscriptionPayment.objects.filter(company=request.user).order_by('-created_at').first()

    if payment and provider_token and not payment.provider_token:
        payment.provider_token = provider_token
        payment.save(update_fields=['provider_token', 'updated_at'])

    # MoneyFusion ne garantit pas l'ordre webhook/retour : on revérifie ici aussi par sécurité.
    if payment and payment.status == 'pending':
        payment = _verify_and_apply_payment(payment)

    return render(request, 'subscription_return.html', {'payment': payment})