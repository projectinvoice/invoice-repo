"""
Pages publiques liées depuis le footer de la landing page :
Centre d'aide, Contact, Statut du service, Conditions d'utilisation, Confidentialité.
"""
from ._common import *  # noqa: F401,F403
from django.db import connection
from django.core.mail import EmailMessage
from django.core import signing
import logging
import time

logger = logging.getLogger(__name__)

# Anti-robot : délai minimum (secondes) entre l'affichage du formulaire et son envoi
CONTACT_MIN_FILL_SECONDS = 3
# Durée de validité du formulaire (secondes)
CONTACT_MAX_AGE_SECONDS = 60 * 60 * 6


def help_center(request):
    """Centre d'aide : FAQ organisée par thème, en pur contenu statique."""
    return render(request, 'help_center.html')


@require_http_methods(["GET", "POST"])
def contact(request):
    """Formulaire de contact public : envoie un email à l'équipe support."""
    sent = False
    error = None

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        subject = request.POST.get("subject", "").strip()
        message = request.POST.get("message", "").strip()

        # --- Protection anti-robot ---
        # 1) Champ piège (honeypot) : invisible pour un humain, rempli par les robots.
        honeypot_filled = bool(request.POST.get("website", "").strip())
        # 2) Jeton horodaté et signé : un robot qui poste instantanément (ou sans jeton) est rejeté.
        looks_like_bot = honeypot_filled
        if not looks_like_bot:
            try:
                issued_at = signing.loads(
                    request.POST.get("form_token", ""),
                    salt="contact-form",
                    max_age=CONTACT_MAX_AGE_SECONDS,
                )
                if time.time() - float(issued_at) < CONTACT_MIN_FILL_SECONDS:
                    looks_like_bot = True
            except (signing.BadSignature, ValueError, TypeError):
                looks_like_bot = True

        if looks_like_bot:
            # On répond comme si tout allait bien, sans envoyer d'email,
            # pour ne donner aucune information au robot.
            logger.warning("Contact form: soumission suspecte ignorée (honeypot=%s)", honeypot_filled)
            sent = True
        elif not name or not email or not message:
            error = "Merci de renseigner votre nom, votre email et votre message."
        else:
            full_subject = f"[Contact InvoiceApp] {subject}" if subject else "[Contact InvoiceApp] Nouveau message"
            body = (
                f"Nouveau message depuis le formulaire de contact public.\n\n"
                f"Nom : {name}\n"
                f"Email : {email}\n"
                f"Sujet : {subject or '(non précisé)'}\n\n"
                f"Message :\n{message}\n"
            )
            try:
                email_msg = EmailMessage(
                    subject=full_subject,
                    body=body,
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    to=[settings.SUPPORT_EMAIL],
                    reply_to=[email],
                )
                email_msg.send(fail_silently=False)
                sent = True
            except Exception:
                error = "L'envoi a échoué. Réessayez plus tard ou écrivez-nous directement à " + settings.SUPPORT_EMAIL

    return render(request, 'contact.html', {
        'sent': sent,
        'error': error,
        'support_email': settings.SUPPORT_EMAIL,
        'form_token': signing.dumps(time.time(), salt="contact-form"),
    })


def service_status(request):
    """Statut du service : vérifie en direct la disponibilité des composants clés
    (base de données, paiement des abonnements, envoi d'emails) plutôt que d'afficher
    une page purement statique."""

    # Base de données : une requête triviale suffit à vérifier la connexion
    db_ok = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        db_ok = False

    email_backend = getattr(settings, 'EMAIL_BACKEND', '')
    email_lower = email_backend.lower()
    if 'console' in email_lower or 'locmem' in email_lower:
        email_status = 'degraded'
        email_detail = 'Mode développement : emails affichés dans les logs serveur, non réellement envoyés'
    elif 'brevo' in email_lower:
        brevo_key = getattr(settings, 'BREVO_API_KEY', '')
        if brevo_key:
            email_status = 'operational'
            email_detail = 'Emails transactionnels via Brevo (activation, réinitialisation, factures...)'
        else:
            email_status = 'degraded'
            email_detail = 'Backend Brevo actif mais BREVO_API_KEY non configurée'
    else:
        email_status = 'operational'
        email_detail = 'Emails transactionnels (activation, réinitialisation...)'

    components = [
        {
            'name': 'Application web',
            'status': 'operational',
            'detail': 'Pages et connexion utilisateur',
        },
        {
            'name': 'Base de données',
            'status': 'operational' if db_ok else 'down',
            'detail': 'Stockage des ventes, clients, factures et stock',
        },
        {
            'name': 'Paiement des abonnements',
            'status': 'operational' if settings.MONEYFUSION_API_URL else 'disabled',
            'detail': 'Paiement en ligne via MoneyFusion' if settings.MONEYFUSION_API_URL else "Non configuré sur cette instance",
        },
        {
            'name': 'Envoi d\'emails',
            'status': email_status,
            'detail': email_detail,
        },
    ]

    all_operational = all(c['status'] == 'operational' for c in components if c['status'] != 'disabled')

    return render(request, 'service_status.html', {
        'components': components,
        'all_operational': all_operational,
        'checked_at': timezone.now(),
    })


def terms_of_service(request):
    """Conditions d'utilisation (contenu statique)."""
    return render(request, 'terms.html', {'last_updated': '1er septembre 2026'})


def privacy_policy(request):
    """Politique de confidentialité (contenu statique)."""
    return render(request, 'privacy.html', {'last_updated': '1er septembre 2026'})


_CURRENCY_SYMBOLS = {'XOF': 'FCFA', 'EUR': '€', 'USD': '$'}


def _format_xof(value):
    return f"{int(value):,}".replace(",", " ")


def _plan_display_prices(plan):
    """Prix d'un plan dans chaque devise, déjà formatés pour la page Tarifs (le paiement reste en FCFA)."""
    prices = {}
    for currency, _label in CURRENCY_CHOICES:
        monthly = plan.display_price('monthly', currency)
        annual = plan.display_price('annual', currency)

        def fmt(value):
            if value is None:
                return None
            return _format_xof(value) if currency == 'XOF' else f"{value:.2f}"

        entry = {
            'monthly': fmt(monthly), 'annual': fmt(annual),
            'symbol': _CURRENCY_SYMBOLS.get(currency, currency),
            'altMonthly': '', 'altAnnual': '',
        }
        if monthly is not None and annual is not None:
            if currency == 'XOF':
                entry['altAnnual'] = f"Soit {_format_xof(annual)} FCFA / an en paiement annuel"
                entry['altMonthly'] = f"Soit {_format_xof(monthly)} FCFA / mois en paiement mensuel"
            else:
                def approx(value):
                    shown = f"{value:.2f}"
                    return f"~{shown.replace('.', ',')} €" if currency == 'EUR' else f"~${shown}"
                entry['altAnnual'] = f"Soit {approx(annual)} / an ({_format_xof(plan.price_annual)} FCFA)"
                entry['altMonthly'] = f"Soit {approx(monthly)} / mois ({_format_xof(plan.price_monthly)} FCFA)"
        prices[currency] = entry
    return prices


def pricing_page(request):
    """Page de tarification (pricing.html) : cartes, tableau comparatif et FAQ générés à partir
    des plans d'abonnement actifs (gérés dans l'administration Django)."""
    selected_currency = request.GET.get('currency', '').upper()
    valid_currencies = [code for code, _ in CURRENCY_CHOICES]

    if selected_currency not in valid_currencies:
        if request.user.is_authenticated and hasattr(request.user, 'default_currency'):
            selected_currency = request.user.default_currency
        else:
            selected_currency = 'XOF'  # Devise de référence par défaut

    plans = list(SubscriptionPlan.objects.filter(is_active=True))
    pricing_plans = []
    plans_data = []
    best_saving_percent = 0
    for plan in plans:
        pricing_plans.append({
            'code': plan.code,
            'name': plan.name,
            'badge': plan.badge,
            'target': plan.target,
            'agents_text': plan.agents_text,
            'features': plan.features_list,
            'is_featured': plan.is_featured,
            'price_monthly': _format_xof(plan.price_monthly) if plan.price_monthly is not None else None,
            'price_annual': _format_xof(plan.price_annual) if plan.price_annual is not None else None,
        })
        plans_data.append({'code': plan.code, 'prices': _plan_display_prices(plan)})
        if plan.price_monthly and plan.price_annual:
            year_in_months = plan.price_monthly * 12
            percent = round((year_in_months - plan.price_annual) / year_in_months * 100)
            best_saving_percent = max(best_saving_percent, percent)

    context = {
        'selected_currency': selected_currency,
        'currencies': CURRENCY_CHOICES,
        'pricing_plans': pricing_plans,
        'plans_data': plans_data,
        'best_saving_percent': best_saving_percent,
        'faq_monthly_summary': ", ".join(f"{_format_xof(plan.price_monthly)} FCFA pour {plan.name}" for plan in plans if plan.price_monthly is not None),
        'faq_annual_summary': ", ".join(f"{_format_xof(plan.price_annual)} FCFA pour {plan.name}" for plan in plans if plan.price_annual is not None),
        'is_authenticated': request.user.is_authenticated,
        'user_company': request.user if request.user.is_authenticated else None,
        'subscription': getattr(request.user, 'subscription', None) if request.user.is_authenticated else None,
    }
    return render(request, 'pricing.html', context)
