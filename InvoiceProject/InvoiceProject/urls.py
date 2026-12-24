"""
URL configuration for InvoiceProject project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from InvoiceApp import views as invoice_views

urlpatterns = [
    path('', invoice_views.landing, name='landing'),
    path('tarifs/', invoice_views.pricing_page, name='pricing'),
    path('centre-aide/', invoice_views.help_center, name='help_center'),
    path('contact/', invoice_views.contact, name='contact'),
    path('statut/', invoice_views.service_status, name='service_status'),
    path('conditions-utilisation/', invoice_views.terms_of_service, name='terms_of_service'),
    path('confidentialite/', invoice_views.privacy_policy, name='privacy_policy'),
    path('wendkuni-moctar-pilotes-de-merchandblock', admin.site.urls),
    path('register/', invoice_views.register_company, name='register'),
    path('login/', invoice_views.login_view, name='login'),
    path('mot-de-passe-oublie/', invoice_views.forgot_password, name='forgot_password'),
    path('reinitialiser-mot-de-passe/<uidb64>/<token>/', invoice_views.reset_password_confirm, name='reset_password_confirm'),
    path('activer-compte/<uidb64>/<token>/', invoice_views.activate_account, name='activate_account'),
    path('renvoyer-activation/', invoice_views.resend_activation_email, name='resend_activation_email'),
    path('logout/', invoice_views.logout_view, name='logout'),
    path('dashboard/', invoice_views.dashboard, name='dashboard'),
    path('api/dashboard/ca/', invoice_views.api_dashboard_ca, name='api_dashboard_ca'),

    path('company-settings/', invoice_views.company_settings, name='company_settings'),
    path('manage-agent-roles/', invoice_views.manage_agent_roles, name='manage_agent_roles'),

    # Abonnement & paiement MoneyFusion
    path('subscription/', invoice_views.subscription_page, name='subscription'),
    path('subscription/pay/', invoice_views.initiate_subscription_payment, name='initiate_subscription_payment'),
    path('subscription/webhook/', invoice_views.moneyfusion_webhook, name='moneyfusion_webhook'),
    path('subscription/return/', invoice_views.moneyfusion_return, name='moneyfusion_return'),
    path('subscription/promo-code/', invoice_views.apply_promo_code, name='apply_promo_code'),

    # Gestion des codes promo (réservé au staff)
    path('admin-tools/promo-codes/', invoice_views.promo_codes_admin, name='promo_codes_admin'),
    path('admin-tools/promo-codes/create/', invoice_views.create_promo_code, name='create_promo_code'),
    path('admin-tools/promo-codes/<int:promo_id>/toggle/', invoice_views.toggle_promo_code, name='toggle_promo_code'),

    # Gestion des plans d'abonnement (réservé au staff, comme les codes promo)
    path('admin-tools/plans/', invoice_views.plans_admin, name='plans_admin'),
    path('admin-tools/plans/save/', invoice_views.save_plan, name='save_plan'),
    path('admin-tools/plans/<int:plan_id>/toggle/', invoice_views.toggle_plan, name='toggle_plan'),
    path('admin-tools/plans/<int:plan_id>/delete/', invoice_views.delete_plan, name='delete_plan'),
    
    # List views for all entities
    path('list-agents/', invoice_views.list_agents, name='list_agents'),
    path('list-engines/', invoice_views.list_engines, name='list_engines'),
    path('list-products/', invoice_views.list_products, name='list_products'),
    path('list-clients/', invoice_views.list_clients, name='list_clients'),
    path('list-suppliers/', invoice_views.list_suppliers, name='list_suppliers'),
    path('list-supplies/', invoice_views.list_supplies, name='list_supplies'),
    path('list-sales/', invoice_views.list_sales, name='list_sales'),
    path('list-invoices/', invoice_views.list_invoices, name='list_invoices'),
    
    path('change-password/', invoice_views.change_password, name='change_password'),
    path('delete-account/', invoice_views.delete_account, name='delete_account'),

    path('add-agent-role/', invoice_views.add_agent_role, name='add_agent_role'),
    path('delete-agent-role/', invoice_views.delete_agent_role, name='delete_agent_role'),
    path('add-agent/', invoice_views.add_agent, name='add_agent'),
    path('delete-agent/', invoice_views.delete_agent, name='delete_agent'),
    path('add-engine/', invoice_views.add_engine, name='add_engine'),
    path('delete-engine/', invoice_views.delete_engine, name='delete_engine'),
    path('add-product/', invoice_views.add_product, name='add_product'),
    path('delete-product/', invoice_views.delete_product, name='delete_product'),
    path('import-products/', invoice_views.import_products, name='import_products'),
    path('modele-import-produits/', invoice_views.product_import_template, name='product_import_template'),
    path('add-client/', invoice_views.add_client, name='add_client'),
    path('delete-client/', invoice_views.delete_client, name='delete_client'),
    path('add-supplier/', invoice_views.add_supplier, name='add_supplier'),
    path('delete-supplier/', invoice_views.delete_supplier, name='delete_supplier'),
    path('add-supply/', invoice_views.add_supply, name='add_supply'),
    path('delete-supply/', invoice_views.delete_supply, name='delete_supply'),
    path('add-sale/', invoice_views.add_sale, name='add_sale'),
    path('delete-sale/', invoice_views.delete_sale, name='delete_sale'),
    path('add-invoice/', invoice_views.add_invoice, name='add_invoice'),
    path('delete-invoice/', invoice_views.delete_invoice, name='delete_invoice'),
    path('record-invoice-payment/', invoice_views.record_invoice_payment, name='record_invoice_payment'),
    path('invoices/<int:invoice_id>/pdf/', invoice_views.invoice_pdf, name='invoice_pdf'),
    path('invoices/<int:invoice_id>/send-email/', invoice_views.send_invoice_email, name='send_invoice_email'),
    path('invoices/<int:invoice_id>/send-whatsapp/', invoice_views.send_invoice_whatsapp_api, name='send_invoice_whatsapp'),

    # WhatsApp Business Cloud API — Webhook officiel Meta (GET challenge / POST accusés)
    path('api/whatsapp/webhook/', invoice_views.whatsapp_webhook, name='whatsapp_webhook'),

    # Espace vendeur (agents) — authentification séparée par code entreprise + PIN
    path('vendeur/login/', invoice_views.vendor_login, name='vendor_login'),
    path('vendeur/logout/', invoice_views.vendor_logout, name='vendor_logout'),
    path('vendeur/', invoice_views.vendor_dashboard, name='vendor_dashboard'),
    path('vendeur/vente/', invoice_views.vendor_add_sale, name='vendor_add_sale'),
    path('vendeur/factures/<int:invoice_id>/pdf/', invoice_views.vendor_invoice_pdf, name='vendor_invoice_pdf'),
    path('vendeur/factures/<int:invoice_id>/send-email/', invoice_views.vendor_send_invoice_email, name='vendor_send_invoice_email'),
    path('vendeur/factures/<int:invoice_id>/send-whatsapp/', invoice_views.vendor_send_invoice_whatsapp_api, name='vendor_send_invoice_whatsapp'),
    path('vendeur/paiement/', invoice_views.vendor_add_payment, name='vendor_add_payment'),

    # Stock vendeur (chargement / retour de tournée) — géré par l'admin
    path('stock-loads/', invoice_views.list_stock_loads, name='list_stock_loads'),
    path('add-stock-load/', invoice_views.add_stock_load, name='add_stock_load'),
    path('delete-stock-load/', invoice_views.delete_stock_load, name='delete_stock_load'),
    path('add-stock-return/', invoice_views.add_stock_return, name='add_stock_return'),
    path('delete-stock-return/', invoice_views.delete_stock_return, name='delete_stock_return'),

]

if not getattr(settings, 'USE_CLOUDFLARE_R2', False):
    from django.views.static import serve
    from django.urls import re_path
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]