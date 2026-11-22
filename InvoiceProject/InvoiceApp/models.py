import json
import random
import string
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone
from django.contrib.auth.models import AbstractUser
from django.contrib.auth.hashers import make_password, check_password

# Devises supportées par la plateforme (utilisée par l'entreprise, les produits,
# les approvisionnements et les ventes)
CURRENCY_CHOICES = [
    ('EUR', 'Euro (€)'),
    ('USD', 'Dollar US ($)'),
    ('XOF', 'Franc CFA (FCFA)'),
]

# ═══════════════════════════════════════════════════════════════
# Abonnement — les formules (Essentiel, Business, …) ne sont plus codées en dur :
# elles se gèrent dans l'administration Django (« Plans d'abonnement »).
# Voir le modèle SubscriptionPlan plus bas.
# ═══════════════════════════════════════════════════════════════

# Périodicités proposées pour chaque plan (durée d'accès accordée par paiement)
PLAN_PERIODS = {
    'monthly': {'label': 'Mensuel', 'days': 30, 'period_label': '30 jours', 'unit': 'mois'},
    'annual': {'label': 'Annuel', 'days': 365, 'period_label': '1 an', 'unit': 'an'},
}

# Codes d'abonnement historiques (anciennes données) -> code actuel équivalent
LEGACY_PLAN_ALIASES = {
    'monthly': 'essential_monthly',
    'annual': 'essential_annual',
    'test': 'test_monthly',
}

# Équivalences indicatives pour l'affichage des prix en EUR / USD (le paiement reste en FCFA)
XOF_PER_EUR = Decimal('655.957')   # parité fixe officielle du Franc CFA
XOF_PER_USD = Decimal('600')

# Limite de vendeurs appliquée quand le plan d'une entreprise est introuvable
DEFAULT_MAX_AGENTS = 10

TRIAL_DURATION_DAYS = 7

# Modèle utilisateur personnalisé (l'entreprise elle-même est l'utilisateur)
class User(AbstractUser):
    logo = models.ImageField(upload_to="company_logos/", blank=True, null=True, verbose_name="Logo de l'entreprise")
    # Champs supplémentaires pour l'entreprise
    company_name = models.CharField(max_length=255, verbose_name="Nom de l'entreprise")
    company_email = models.EmailField(blank=True, null=True,verbose_name="Adresse email")
    phone = models.CharField(max_length=20, blank=True, verbose_name="Téléphone")
    address = models.TextField(blank=True, verbose_name="Adresse")
    add_date = models.DateTimeField(auto_now_add=True, verbose_name="Date d'inscription",blank=True, null=True,)
    # Devise unique de l'entreprise : définie une seule fois à l'inscription,
    # puis héritée automatiquement par les produits, approvisionnements et ventes
    default_currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default='EUR', verbose_name="Devise de l'entreprise")

    # Code que l'entreprise communique à ses vendeurs pour se connecter à leur espace dédié
    agent_login_code = models.CharField(max_length=8, unique=True, blank=True, verbose_name="Code de connexion vendeurs")
    # Compteur utilisé pour générer les numéros de facture de façon séquentielle et sans collision
    next_invoice_number = models.PositiveIntegerField(default=1, verbose_name="Prochain numéro de facture")

    def save(self, *args, **kwargs):
        if not self.agent_login_code:
            self.agent_login_code = self._generate_unique_login_code()
        super().save(*args, **kwargs)

    def _generate_unique_login_code(self):
        alphabet = string.ascii_uppercase + string.digits
        while True:
            code = ''.join(random.choices(alphabet, k=6))
            if not User.objects.filter(agent_login_code=code).exists():
                return code

    @property
    def logo_url(self):
        """Retourne l'URL du logo de manière sécurisée (aucun crash si stockage indisponible)."""
        if not self.logo:
            return None
        try:
            return self.logo.url
        except Exception:
            return None

    def __str__(self):
        return self.company_name

    class Meta:
        verbose_name = "Entreprise"
        verbose_name_plural = "Entreprises"

# Modèle pour les rôles d'agent
class AgentRole(models.Model):
    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='agent_roles', verbose_name="Entreprise")
    name = models.CharField(max_length=100, verbose_name="Nom du rôle")
    description = models.TextField(blank=True, verbose_name="Description")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Date de création")

    def __str__(self):
        return self.name

    class Meta:
        verbose_name = "Rôle d'agent"
        verbose_name_plural = "Rôles d'agents"
        unique_together = ('company', 'name')
        ordering = ['-created_at']

# Modèle pour les agents (sous-utilisateurs ajoutés par l'entreprise)
class Agent(models.Model):
    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='agents', verbose_name="Entreprise")
    name = models.CharField(max_length=255, verbose_name="Nom")
    email = models.EmailField(blank=True, verbose_name="Email")
    phone = models.CharField(max_length=20, blank=True, verbose_name="Téléphone")
    role = models.ForeignKey(AgentRole, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Rôle")
    engine = models.ForeignKey('Engine', on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_agents', verbose_name="Engin par défaut")
    pin_hash = models.CharField(max_length=128, blank=True, verbose_name="PIN (haché)")
    is_active = models.BooleanField(default=True, verbose_name="Accès actif")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Date de création")

    def set_pin(self, raw_pin):
        self.pin_hash = make_password(raw_pin)

    def check_pin(self, raw_pin):
        if not self.pin_hash:
            return False
        return check_password(raw_pin, self.pin_hash)

    def __str__(self):
        return f"{self.name} ({self.company.company_name})"

    class Meta:
        verbose_name = "Agent"
        verbose_name_plural = "Agents"
        ordering = ['-created_at']

# Modèle pour les engins/équipements
class Engine(models.Model):
    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='engines', verbose_name="Entreprise")
    name = models.CharField(max_length=255, verbose_name="Nom de l'engin")
    description = models.TextField(blank=True, verbose_name="Description")
    serial_number = models.CharField(max_length=100, blank=True, verbose_name="Numéro de série")
    status = models.CharField(max_length=50, choices=[
        ('active', 'Actif'),
        ('inactive', 'Inactif'),
        ('maintenance', 'En maintenance')
    ], default='active', verbose_name="Statut")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Date de création")

    def __str__(self):
        return f"{self.name} ({self.company.company_name})"

    class Meta:
        verbose_name = "Engin"
        verbose_name_plural = "Engins"
        ordering = ['-created_at']

# Modèle pour les produits
class Product(models.Model):
    CURRENCY_CHOICES = CURRENCY_CHOICES

    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='products', verbose_name="Entreprise")
    image = models.ImageField(upload_to="product_images/", blank=True, null=True, verbose_name="Image du produit")
    name = models.CharField(max_length=255, verbose_name="Nom du produit")
    description = models.TextField(blank=True, verbose_name="Description")
    price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Prix")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default='EUR', verbose_name="Devise")
    stock_quantity = models.PositiveIntegerField(default=0, verbose_name="Quantité en stock")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Date de création")

    @property
    def image_url(self):
        """Retourne l'URL de l'image de manière sécurisée (aucun crash si stockage indisponible)."""
        if not self.image:
            return None
        try:
            return self.image.url
        except Exception:
            return None

    def __str__(self):
        return f"{self.name} ({self.company.company_name})"

    @property
    def formatted_price(self):
        """Retourne le prix formaté avec le bon symbole selon la devise."""
        symbols = {'EUR': '€', 'USD': '$', 'XOF': 'FCFA'}
        symbol = symbols.get(self.currency, self.currency)
        if self.currency == 'XOF':
            amount = f"{self.price:,.0f}".replace(',', ' ')
        else:
            amount = f"{self.price:,.2f}".replace(',', ' ')
        return f"{symbol}{amount}" if self.currency == 'USD' else f"{amount} {symbol}"

    class Meta:
        verbose_name = "Produit"
        verbose_name_plural = "Produits"
        ordering = ['-created_at']

# Modèle pour les clients
class Client(models.Model):
    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='clients', verbose_name="Entreprise")
    name = models.CharField(max_length=255, verbose_name="Nom du client")
    shop_name = models.CharField(max_length=255, blank=True, verbose_name="Nom du magasin")
    email = models.EmailField(blank=True, verbose_name="Email")
    phone = models.CharField(max_length=20, blank=True, verbose_name="Téléphone")
    address = models.TextField(blank=True, verbose_name="Adresse")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Date de création")

    def __str__(self):
        return f"{self.name} ({self.company.company_name})"

    class Meta:
        verbose_name = "Client"
        verbose_name_plural = "Clients"
        ordering = ['-created_at']

# Modèle pour les fournisseurs
class Supplier(models.Model):
    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='suppliers', verbose_name="Entreprise")
    name = models.CharField(max_length=255, verbose_name="Nom du fournisseur")
    email = models.EmailField(blank=True, verbose_name="Email")
    phone = models.CharField(max_length=20, blank=True, verbose_name="Téléphone")
    address = models.TextField(blank=True, verbose_name="Adresse")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Date de création")

    def __str__(self):
        return f"{self.name} ({self.company.company_name})"

    class Meta:
        verbose_name = "Fournisseur"
        verbose_name_plural = "Fournisseurs"
        ordering = ['-created_at']

# Modèle pour les approvisionnements (achats de stock)
class Supply(models.Model):
    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='supplies', verbose_name="Entreprise")
    supplier = models.ForeignKey(Supplier, on_delete=models.SET_NULL, null=True, blank=True, related_name='supplies', verbose_name="Fournisseur")
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name="Prix total")
    currency = models.CharField(max_length=3, choices=Product.CURRENCY_CHOICES, default='EUR', verbose_name="Devise")
    date = models.DateTimeField(auto_now_add=True, verbose_name="Date")

    def save(self, *args, **kwargs):
        if self.pk and self.supply_items.exists():
            self.total_price = sum((item.total_price for item in self.supply_items.all()), Decimal('0.00'))
            first_item = self.supply_items.order_by('id').first()
            self.currency = first_item.currency
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Approvisionnement de {self.item_names or 'plusieurs produits'} ({self.company.company_name})"

    @property
    def item_names(self):
        names = [item.product.name for item in self.supply_items.all() if item.product]
        return ', '.join(names)

    @property
    def serialized_items(self):
        items = [
            {
                'product_id': item.product_id,
                'quantity': item.quantity,
                'unit_price': str(item.unit_price),
            }
            for item in self.supply_items.all()
        ]
        return json.dumps(items)

    @property
    def formatted_total_price(self):
        symbols = {'EUR': '€', 'USD': '$', 'XOF': 'FCFA'}
        symbol = symbols.get(self.currency, self.currency)
        amount = f"{self.total_price:,.0f}".replace(',', ' ') if self.currency == 'XOF' else f"{self.total_price:,.2f}".replace(',', ' ')
        return f"{symbol}{amount}" if self.currency == 'USD' else f"{amount} {symbol}"

    class Meta:
        verbose_name = "Approvisionnement"
        verbose_name_plural = "Approvisionnements"
        ordering = ['-date']


class SupplyItem(models.Model):
    supply = models.ForeignKey(Supply, on_delete=models.CASCADE, related_name='supply_items', verbose_name="Approvisionnement")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name='supply_items', verbose_name="Produit")
    quantity = models.PositiveIntegerField(default=1, verbose_name="Quantité")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name="Prix unitaire")
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name="Prix total")
    currency = models.CharField(max_length=3, choices=Product.CURRENCY_CHOICES, default='EUR', verbose_name="Devise")

    def save(self, *args, **kwargs):
        quantity = int(self.quantity)
        unit_price = Decimal(str(self.unit_price))
        self.total_price = Decimal(quantity) * unit_price
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.name if self.product else 'Produit'} x{self.quantity}"

    class Meta:
        verbose_name = "Ligne d'approvisionnement"
        verbose_name_plural = "Lignes d'approvisionnement"

# Modèle pour les ventes
class Sale(models.Model):
    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sales', verbose_name="Entreprise")
    client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True, related_name='sales', verbose_name="Client")
    agent = models.ForeignKey(Agent, on_delete=models.SET_NULL, null=True, blank=True, related_name='sales', verbose_name="Agent")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, related_name='sales', verbose_name="Produit", null=True, blank=True)
    quantity = models.PositiveIntegerField(default=0, verbose_name="Quantité")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name="Prix unitaire")
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name="Prix total")
    currency = models.CharField(max_length=3, choices=Product.CURRENCY_CHOICES, default='EUR', verbose_name="Devise")
    date = models.DateTimeField(auto_now_add=True, verbose_name="Date")

    def save(self, *args, **kwargs):
        if self.pk and self.sale_items.exists():
            self.total_price = sum((item.total_price for item in self.sale_items.all()), Decimal('0.00'))
            first_item = self.sale_items.order_by('id').first()
            self.product = first_item.product
            self.quantity = sum((item.quantity for item in self.sale_items.all()), 0)
            self.unit_price = first_item.unit_price
            self.currency = first_item.currency
        elif self.total_price == Decimal('0.00'):
            self.total_price = self.quantity * self.unit_price
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Vente de {self.item_names or 'plusieurs produits'} à {self.client.name if self.client else 'Client'} ({self.company.company_name})"

    @property
    def item_names(self):
        names = [item.product.name for item in self.sale_items.all() if item.product]
        return ', '.join(names)

    @property
    def serialized_items(self):
        items = [
            {
                'product_id': item.product_id,
                'quantity': item.quantity,
                'unit_price': str(item.unit_price),
            }
            for item in self.sale_items.all()
        ]
        return json.dumps(items)

    @property
    def formatted_total_price(self):
        symbols = {'EUR': '€', 'USD': '$', 'XOF': 'FCFA'}
        symbol = symbols.get(self.currency, self.currency)
        amount = f"{self.total_price:,.0f}".replace(',', ' ') if self.currency == 'XOF' else f"{self.total_price:,.2f}".replace(',', ' ')
        return f"{symbol}{amount}" if self.currency == 'USD' else f"{amount} {symbol}"

    class Meta:
        verbose_name = "Vente"
        verbose_name_plural = "Ventes"
        ordering = ['-date']


class SaleItem(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.CASCADE, related_name='sale_items', verbose_name="Vente")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name='sale_items', verbose_name="Produit")
    quantity = models.PositiveIntegerField(default=1, verbose_name="Quantité")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name="Prix unitaire")
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name="Prix total")
    currency = models.CharField(max_length=3, choices=Product.CURRENCY_CHOICES, default='EUR', verbose_name="Devise")

    def save(self, *args, **kwargs):
        quantity = int(self.quantity)
        unit_price = Decimal(str(self.unit_price))
        self.total_price = Decimal(quantity) * unit_price
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product.name if self.product else 'Produit'} x{self.quantity}"

    class Meta:
        verbose_name = "Ligne de vente"
        verbose_name_plural = "Lignes de vente"

# Modèle pour les factures
class Invoice(models.Model):
    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='invoices', verbose_name="Entreprise")
    sale = models.OneToOneField(Sale, on_delete=models.SET_NULL, null=True, blank=True, related_name='invoice', verbose_name="Vente associée")
    invoice_number = models.CharField(max_length=50, verbose_name="Numéro de facture")
    issued_date = models.DateTimeField(auto_now_add=True, verbose_name="Date d'émission")
    due_date = models.DateField(verbose_name="Date d'échéance")
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name="Montant déjà payé")
    status = models.CharField(max_length=20, choices=[
        ('pending', 'En attente (crédit)'),
        ('partial', 'Paiement partiel'),
        ('paid', 'Payée'),
        ('overdue', 'En retard')
    ], default='pending', verbose_name="Statut")

    # Suivi WhatsApp Business Cloud API (officiel Meta)
    whatsapp_message_id = models.CharField(max_length=120, blank=True, null=True, verbose_name="ID message WhatsApp Meta")
    whatsapp_delivery_status = models.CharField(max_length=20, choices=[
        ('pending', 'En attente'),
        ('sent', 'Envoyé'),
        ('delivered', 'Remis'),
        ('read', 'Lu'),
        ('failed', 'Échec'),
    ], blank=True, null=True, verbose_name="Statut remise WhatsApp")
    whatsapp_delivered_at = models.DateTimeField(blank=True, null=True, verbose_name="Date de remise WhatsApp")
    whatsapp_read_at = models.DateTimeField(blank=True, null=True, verbose_name="Date de lecture WhatsApp")

    def __str__(self):
        return f"Facture {self.invoice_number} ({self.company.company_name})"

    @property
    def balance_due(self):
        """Ce qu'il reste à payer."""
        total = self.sale.total_price if self.sale else Decimal('0.00')
        remaining = total - self.amount_paid
        return remaining if remaining > 0 else Decimal('0.00')

    @property
    def formatted_amount_paid(self):
        return self._format_money(self.amount_paid)

    @property
    def formatted_balance_due(self):
        return self._format_money(self.balance_due)

    def _format_money(self, value):
        currency = self.sale.currency if self.sale else 'EUR'
        symbols = {'EUR': '€', 'USD': '$', 'XOF': 'FCFA'}
        symbol = symbols.get(currency, currency)
        amount = f"{value:,.0f}".replace(',', ' ') if currency == 'XOF' else f"{value:,.2f}".replace(',', ' ')
        return f"{symbol}{amount}" if currency == 'USD' else f"{amount} {symbol}"

    def refresh_status(self):
        """Recalcule le statut à partir du montant payé. À appeler après chaque paiement enregistré."""
        total = self.sale.total_price if self.sale else Decimal('0.00')
        is_past_due = bool(self.due_date and self.due_date < timezone.now().date())
        if self.amount_paid <= 0:
            self.status = 'overdue' if is_past_due else 'pending'
        elif self.amount_paid < total:
            self.status = 'overdue' if is_past_due else 'partial'
        else:
            self.status = 'paid'

    @property
    def whatsapp_status_label(self):
        labels = {
            'sent': '✓ Envoyé',
            'delivered': '✓✓ Remis',
            'read': '✓✓ Lu',
            'failed': '✕ Échec',
            'pending': '⏳ En cours',
        }
        return labels.get(self.whatsapp_delivery_status, '')

    class Meta:
        verbose_name = "Facture"
        verbose_name_plural = "Factures"
        unique_together = ('company', 'invoice_number')
        ordering = ['-issued_date']


# Historique des versements d'une facture (comptant, avance, ou remboursement de crédit)
class Payment(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='payments', verbose_name="Facture")
    amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Montant versé")
    date = models.DateTimeField(auto_now_add=True, verbose_name="Date du versement")
    note = models.CharField(max_length=255, blank=True, verbose_name="Note")
    recorded_by_agent = models.ForeignKey(
        Agent, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='recorded_payments', verbose_name="Enregistré par (vendeur)"
    )

    def __str__(self):
        return f"Versement {self.amount} — Facture {self.invoice.invoice_number}"

    @property
    def formatted_amount(self):
        currency = self.invoice.sale.currency if self.invoice.sale else 'EUR'
        symbols = {'EUR': '€', 'USD': '$', 'XOF': 'FCFA'}
        symbol = symbols.get(currency, currency)
        amount = f"{self.amount:,.0f}".replace(',', ' ') if currency == 'XOF' else f"{self.amount:,.2f}".replace(',', ' ')
        return f"{symbol}{amount}" if currency == 'USD' else f"{amount} {symbol}"

    class Meta:
        verbose_name = "Versement"
        verbose_name_plural = "Versements"
        ordering = ['date']


# ═══════════════════════════════════════════════════════════════
# Stock personnel des vendeurs (chargement / retour de tournée)
# ═══════════════════════════════════════════════════════════════

# Le stock que chaque vendeur transporte réellement (différent du stock magasin)
class AgentStock(models.Model):
    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name='stocks', verbose_name="Agent")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='agent_stocks', verbose_name="Produit")
    quantity = models.PositiveIntegerField(default=0, verbose_name="Quantité chez le vendeur")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name="Prix de vente fixé")
    currency = models.CharField(max_length=3, choices=Product.CURRENCY_CHOICES, default='EUR', verbose_name="Devise")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Dernière mise à jour")

    def __str__(self):
        return f"{self.agent.name} — {self.product.name} ({self.quantity})"

    @property
    def formatted_unit_price(self):
        symbols = {'EUR': '€', 'USD': '$', 'XOF': 'FCFA'}
        symbol = symbols.get(self.currency, self.currency)
        amount = f"{self.unit_price:,.0f}".replace(',', ' ') if self.currency == 'XOF' else f"{self.unit_price:,.2f}".replace(',', ' ')
        return f"{symbol}{amount}" if self.currency == 'USD' else f"{amount} {symbol}"

    class Meta:
        verbose_name = "Stock vendeur"
        verbose_name_plural = "Stocks vendeurs"
        unique_together = ('agent', 'product')


# La "fiche" de chargement : ce que la secrétaire a fait sortir du magasin pour un vendeur
class StockLoad(models.Model):
    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='stock_loads', verbose_name="Entreprise")
    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name='stock_loads', verbose_name="Agent")
    engine = models.ForeignKey(Engine, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_loads', verbose_name="Engin utilisé")
    note = models.CharField(max_length=255, blank=True, verbose_name="Note (ex: destination, tournée)")
    date = models.DateTimeField(auto_now_add=True, verbose_name="Date de chargement")

    def __str__(self):
        return f"Chargement {self.agent.name} du {self.date.strftime('%d/%m/%Y')}"

    class Meta:
        verbose_name = "Chargement"
        verbose_name_plural = "Chargements"
        ordering = ['-date']


class StockLoadItem(models.Model):
    load = models.ForeignKey(StockLoad, on_delete=models.CASCADE, related_name='items', verbose_name="Chargement")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_load_items', verbose_name="Produit")
    quantity = models.PositiveIntegerField(verbose_name="Quantité chargée")
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Prix fixé pour le vendeur")
    currency = models.CharField(max_length=3, choices=Product.CURRENCY_CHOICES, default='EUR', verbose_name="Devise")

    def __str__(self):
        return f"{self.product.name if self.product else 'Produit'} x{self.quantity}"

    class Meta:
        verbose_name = "Ligne de chargement"
        verbose_name_plural = "Lignes de chargement"


# Le retour de marchandise invendue vers le magasin
class StockReturn(models.Model):
    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='stock_returns', verbose_name="Entreprise")
    agent = models.ForeignKey(Agent, on_delete=models.CASCADE, related_name='stock_returns', verbose_name="Agent")
    note = models.CharField(max_length=255, blank=True, verbose_name="Note")
    date = models.DateTimeField(auto_now_add=True, verbose_name="Date de retour")

    def __str__(self):
        return f"Retour {self.agent.name} du {self.date.strftime('%d/%m/%Y')}"

    class Meta:
        verbose_name = "Retour de stock"
        verbose_name_plural = "Retours de stock"
        ordering = ['-date']


class StockReturnItem(models.Model):
    stock_return = models.ForeignKey(StockReturn, on_delete=models.CASCADE, related_name='items', verbose_name="Retour")
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_return_items', verbose_name="Produit")
    quantity = models.PositiveIntegerField(verbose_name="Quantité retournée")

    def __str__(self):
        return f"{self.product.name if self.product else 'Produit'} x{self.quantity}"

    class Meta:
        verbose_name = "Ligne de retour"
        verbose_name_plural = "Lignes de retour"


# ═══════════════════════════════════════════════════════════════
# Plans d'abonnement (gérés depuis l'administration Django)
# ═══════════════════════════════════════════════════════════════

plan_code_validator = RegexValidator(
    r'^[a-z0-9]+(-[a-z0-9]+)*$',
    "Lettres minuscules, chiffres et tirets uniquement (pas d'espace, pas de « _ »).",
)


class SubscriptionPlan(models.Model):
    """Une formule d'abonnement (ex : Essentiel, Business, Pro…).

    Chaque plan peut être proposé en mensuel et/ou en annuel. Les codes d'abonnement utilisés
    pour le paiement sont « <code>_monthly » et « <code>_annual » (ex : essential_monthly).
    Ajouter, modifier ou désactiver un plan ici suffit : l'inscription, la page Tarifs,
    la page « Mon abonnement », le paiement et la limite de vendeurs s'adaptent automatiquement."""

    code = models.CharField(
        max_length=20, unique=True, validators=[plan_code_validator], verbose_name="Code technique",
        help_text="Identifiant court en minuscules, par ex. « pro ». Non modifiable après création.",
    )
    name = models.CharField(max_length=60, verbose_name="Nom affiché", help_text="Par ex. « Essentiel », « Business », « Pro ».")
    badge = models.CharField(
        max_length=60, blank=True, verbose_name="Étiquette (plan mis en avant)",
        help_text="Texte affiché au-dessus de la carte quand le plan est mis en avant (ex : « Équipes en croissance »).",
    )
    target = models.TextField(blank=True, verbose_name="Description / public visé")
    max_agents = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1)], verbose_name="Nombre maximal de vendeurs",
        help_text="Laisser vide pour des vendeurs illimités.",
    )
    agents_label = models.CharField(
        max_length=80, blank=True, verbose_name="Texte sur les vendeurs (facultatif)",
        help_text="Remplace le texte automatique (« Jusqu'à N vendeurs actifs » / « Vendeurs illimités »).",
    )
    price_monthly = models.DecimalField(
        max_digits=10, decimal_places=0, null=True, blank=True, validators=[MinValueValidator(1)],
        verbose_name="Prix mensuel (FCFA)", help_text="Laisser vide si ce plan n'existe pas en formule mensuelle (accès 30 jours).",
    )
    price_annual = models.DecimalField(
        max_digits=10, decimal_places=0, null=True, blank=True, validators=[MinValueValidator(1)],
        verbose_name="Prix annuel (FCFA)", help_text="Laisser vide si ce plan n'existe pas en formule annuelle (accès 365 jours).",
    )
    features = models.TextField(
        blank=True, verbose_name="Avantages inclus",
        help_text="Un avantage par ligne. Entourez un passage de ** ** pour le mettre en gras (ex : **Jusqu'à 10 vendeurs** par entreprise).",
    )
    is_featured = models.BooleanField(default=False, verbose_name="Mis en avant", help_text="Met la carte du plan en valeur sur la page Tarifs.")
    order = models.PositiveSmallIntegerField(default=0, verbose_name="Ordre d'affichage", help_text="Le plus petit s'affiche en premier.")
    is_active = models.BooleanField(
        default=True, verbose_name="Actif",
        help_text="Décoché : le plan n'est plus proposé aux nouveaux clients, mais les entreprises déjà abonnées le conservent.",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Créé le")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Modifié le")

    class Meta:
        verbose_name = "Plan d'abonnement"
        verbose_name_plural = "Plans d'abonnement"
        ordering = ['order', 'id']

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.price_monthly is None and self.price_annual is None:
            raise ValidationError("Renseignez au moins un prix (mensuel et/ou annuel).")

    def price_for(self, period):
        return self.price_monthly if period == 'monthly' else self.price_annual

    @property
    def periods(self):
        """Périodicités effectivement proposées (celles qui ont un prix)."""
        return [period for period in PLAN_PERIODS if self.price_for(period) is not None]

    @property
    def features_list(self):
        return [line.strip() for line in self.features.splitlines() if line.strip()]

    @property
    def agents_text(self):
        if self.agents_label.strip():
            return self.agents_label.strip()
        if self.max_agents is None:
            return "Vendeurs illimités"
        return f"Jusqu'à {self.max_agents} vendeurs actifs"

    @property
    def offer_codes(self):
        """Tous les codes d'abonnement pouvant référencer ce plan (y compris les anciens alias)."""
        codes = [f"{self.code}_{period}" for period in PLAN_PERIODS]
        codes += [alias for alias, target in LEGACY_PLAN_ALIASES.items() if split_plan_code(target)[0] == self.code]
        return codes

    @property
    def subscribers_count(self):
        """Nombre d'abonnements et de paiements qui référencent ce plan."""
        codes = self.offer_codes
        return (
            Subscription.objects.filter(plan__in=codes).count()
            + SubscriptionPayment.objects.filter(plan__in=codes).count()
        )

    def display_price(self, period, currency):
        """Prix formaté pour l'affichage dans une devise (le paiement reste en FCFA)."""
        xof = self.price_for(period)
        if xof is None:
            return None
        if currency == 'EUR':
            return (xof / XOF_PER_EUR).quantize(Decimal('0.01'))
        if currency == 'USD':
            return (xof / XOF_PER_USD).quantize(Decimal('0.01'))
        return xof


def canonical_plan_code(code):
    """Convertit un ancien code (monthly, annual, test) en code actuel."""
    code = code or ''
    return LEGACY_PLAN_ALIASES.get(code, code)


def split_plan_code(code):
    """'essential_monthly' -> ('essential', 'monthly'). Retourne (None, None) si le code est invalide."""
    tier, _, period = canonical_plan_code(code).rpartition('_')
    if tier and period in PLAN_PERIODS:
        return tier, period
    return None, None


class PlanOffer:
    """Une formule achetable : un plan + une périodicité (ex : Essentiel — Mensuel)."""

    def __init__(self, plan, period):
        self.plan = plan
        self.period = period

    @property
    def code(self):
        return f"{self.plan.code}_{self.period}"

    @property
    def price(self):
        return self.plan.price_for(self.period)

    @property
    def label(self):
        return f"{self.plan.name} — {PLAN_PERIODS[self.period]['label']}"

    @property
    def days(self):
        return PLAN_PERIODS[self.period]['days']

    @property
    def period_label(self):
        return PLAN_PERIODS[self.period]['period_label']

    @property
    def is_purchasable(self):
        return bool(self.plan.is_active and self.price)

    @property
    def savings(self):
        """Économie (FCFA) d'un paiement annuel par rapport à 12 mois en mensuel, ou None."""
        if self.period != 'annual' or self.plan.price_monthly is None or self.price is None:
            return None
        saving = self.plan.price_monthly * 12 - self.price
        return saving if saving > 0 else None


def get_offer(code, only_active=False):
    """Retrouve la formule correspondant à un code d'abonnement (ou None).
    only_active=True : refuse les plans désactivés."""
    tier_code, period = split_plan_code(code)
    if not tier_code:
        return None
    plan = SubscriptionPlan.objects.filter(code=tier_code).first()
    if plan is None or plan.price_for(period) is None:
        return None
    offer = PlanOffer(plan, period)
    if only_active and not offer.is_purchasable:
        return None
    return offer


def list_offers(only_active=True):
    """Toutes les formules proposées, dans l'ordre d'affichage (plan par plan, mensuel puis annuel)."""
    plans = SubscriptionPlan.objects.all()
    if only_active:
        plans = plans.filter(is_active=True)
    offers = []
    for plan in plans:
        for period in plan.periods:
            offers.append(PlanOffer(plan, period))
    return offers


def suggest_upgrade_plan(current_limit):
    """Plan actif le plus proche offrant plus de vendeurs que `current_limit` (ou None)."""
    candidates = [
        plan for plan in SubscriptionPlan.objects.filter(is_active=True)
        if plan.max_agents is None or (current_limit is not None and plan.max_agents > current_limit)
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda plan: (float('inf') if plan.max_agents is None else plan.max_agents, plan.order, plan.id))


def agent_limit_error_message(plan, limit, current_count=None):
    """Message affiché quand l'entreprise atteint son plafond de vendeurs."""
    name = plan.name if plan else "actuel"
    message = f"Limite atteinte : le plan {name} autorise au maximum {limit} vendeurs. "
    if current_count is not None:
        message += f"Votre entreprise compte actuellement {current_count} vendeur(s). "
    upgrade = suggest_upgrade_plan(limit)
    if upgrade:
        message += f"Pour ajouter des vendeurs supplémentaires, passez au plan {upgrade.name}."
    else:
        message += "Pour ajouter des vendeurs supplémentaires, contactez-nous."
    return message


# ═══════════════════════════════════════════════════════════════
# Abonnement de l'entreprise (essai gratuit de 7 jours + plan payant)
# ═══════════════════════════════════════════════════════════════

class Subscription(models.Model):
    """Un seul abonnement par entreprise : suit l'essai gratuit, les codes promo et l'accès payant."""
    company = models.OneToOneField(User, on_delete=models.CASCADE, related_name='subscription', verbose_name="Entreprise")
    plan = models.CharField(max_length=30, verbose_name="Plan choisi")
    trial_end_date = models.DateTimeField(verbose_name="Fin de l'essai gratuit")
    # Date jusqu'à laquelle l'accès payant est valide (rempli/étendu à chaque paiement réussi)
    active_until = models.DateTimeField(null=True, blank=True, verbose_name="Accès payant valide jusqu'au")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Date de création")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Dernière mise à jour")

    def __str__(self):
        return f"Abonnement {self.get_plan_display()} — {self.company.company_name}"

    @property
    def offer(self):
        """Formule (plan + périodicité) correspondant au code `plan`, ou None. Mis en cache par instance."""
        cached = getattr(self, '_offer_cache', None)
        if cached is None or cached[0] != self.plan:
            cached = (self.plan, get_offer(self.plan))
            self._offer_cache = cached
        return cached[1]

    @property
    def plan_tier(self):
        offer = self.offer
        return offer.plan if offer else None

    def get_plan_display(self):
        offer = self.offer
        return offer.label if offer else (self.plan or "—")

    @property
    def price(self):
        offer = self.offer
        return offer.price if offer and offer.price is not None else Decimal('0')

    @property
    def promo_active_until(self):
        """Date la plus lointaine offerte par un code promo utilisé par cette entreprise (ou None)."""
        latest = self.company.promo_redemptions.order_by('-expires_at').first()
        return latest.expires_at if latest else None

    @property
    def status(self):
        """'active' (paiement en cours), 'promo' (code promo en cours), 'trial' (essai gratuit),
        sinon 'expired'. Priorité : paiement > code promo > essai."""
        now = timezone.now()
        if self.active_until and self.active_until >= now:
            return 'active'
        promo_until = self.promo_active_until
        if promo_until and promo_until >= now:
            return 'promo'
        if self.trial_end_date and self.trial_end_date >= now:
            return 'trial'
        return 'expired'

    @property
    def is_blocked(self):
        """True dès que ni le paiement, ni un code promo, ni l'essai ne couvrent la période en cours."""
        return self.status == 'expired'

    @property
    def access_expiry_date(self):
        """Date d'expiration de l'accès actuellement en vigueur, selon le statut courant (ou None si expiré)."""
        status = self.status
        if status == 'active':
            return self.active_until
        if status == 'promo':
            return self.promo_active_until
        if status == 'trial':
            return self.trial_end_date
        return None

    @property
    def days_left(self):
        """Jours restants avant la fin de l'accès en cours (essai ou code promo), 0 si payant ou expiré."""
        if self.status not in ('trial', 'promo'):
            return 0
        expiry = self.access_expiry_date
        if not expiry:
            return 0
        remaining = expiry - timezone.now()
        return max(0, remaining.days + (1 if remaining.seconds > 0 else 0))

    @property
    def access_days_remaining(self):
        """Jours restants avant la fin de l'accès en cours, quel qu'il soit
        (essai, code promo, OU abonnement payant). Contrairement à `days_left`
        (limité à l'essai/promo), celle-ci couvre aussi l'abonnement actif —
        utilisée pour l'avertissement discret affiché à l'approche de l'échéance.
        Retourne None si l'accès est déjà expiré."""
        if self.status not in ('trial', 'promo', 'active'):
            return None
        expiry = self.access_expiry_date
        if not expiry:
            return None
        remaining = expiry - timezone.now()
        return max(0, remaining.days + (1 if remaining.seconds > 0 else 0))

    # Conservé pour compatibilité (anciens templates) — identique à `days_left`
    @property
    def days_left_in_trial(self):
        return self.days_left

    @property
    def is_business_plan(self):
        """Conservé pour compatibilité : True si le plan n'a pas de plafond de vendeurs."""
        return self.max_agents_allowed is None

    @property
    def max_agents_allowed(self):
        """Nombre maximal de vendeurs autorisés par le plan (None = illimité).
        Si le plan est introuvable (anciennes données), la limite par défaut s'applique."""
        plan = self.plan_tier
        if plan is None:
            return DEFAULT_MAX_AGENTS
        return plan.max_agents

    def can_add_agent(self):
        """Vérifie si l'entreprise a le droit d'ajouter un nouveau vendeur selon son plan."""
        limit = self.max_agents_allowed
        if limit is None:
            return True, None
        current_count = self.company.agents.count()
        if current_count >= limit:
            return False, agent_limit_error_message(self.plan_tier, limit, current_count)
        return True, None

    def extend_after_payment(self):
        """Étend l'accès payant d'une période (30 jours pour le mensuel, 365 pour l'annuel)
        et réactive automatiquement le compte de l'entreprise s'il était désactivé.
        Repart de la date d'expiration actuelle si elle est encore dans le futur (paiement en avance),
        sinon repart de maintenant."""
        now = timezone.now()
        base = self.active_until if (self.active_until and self.active_until > now) else now
        period = split_plan_code(self.plan)[1] or 'monthly'
        delta_days = PLAN_PERIODS[period]['days']
        self.active_until = base + timezone.timedelta(days=delta_days)
        self.save(update_fields=['plan', 'active_until', 'updated_at'])
        if self.company_id and not self.company.is_active:
            self.company.is_active = True
            self.company.save(update_fields=['is_active'])

    class Meta:
        verbose_name = "Abonnement"
        verbose_name_plural = "Abonnements"


# Historique des tentatives de paiement d'abonnement via MoneyFusion
class SubscriptionPayment(models.Model):
    STATUS_CHOICES = [
        ('pending', 'En attente'),
        ('success', 'Réussi'),
        ('failed', 'Échoué'),
    ]

    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='subscription_payments', verbose_name="Entreprise")
    plan = models.CharField(max_length=30, verbose_name="Plan payé")
    amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Montant (FCFA)")
    transaction_id = models.CharField(max_length=100, unique=True, verbose_name="ID de transaction interne")
    provider_token = models.CharField(max_length=150, blank=True, db_index=True, verbose_name="Token MoneyFusion (tokenPay)")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='pending', verbose_name="Statut")
    payment_method = models.CharField(max_length=50, blank=True, verbose_name="Moyen de paiement")
    operator_id = models.CharField(max_length=100, blank=True, verbose_name="Référence opérateur")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Date de création")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Dernière mise à jour")

    def __str__(self):
        return f"Paiement {self.transaction_id} — {self.company.company_name} ({self.get_status_display()})"

    def get_plan_display(self):
        offer = get_offer(self.plan)
        return offer.label if offer else (self.plan or "—")

    class Meta:
        verbose_name = "Paiement d'abonnement"
        verbose_name_plural = "Paiements d'abonnement"
        ordering = ['-created_at']


# ═══════════════════════════════════════════════════════════════
# Codes promo (ex : 1 mois offert aux premiers utilisateurs)
# ═══════════════════════════════════════════════════════════════

def generate_promo_code():
    """Génère un code promo aléatoire lisible (ex: A3F9-K2QZ)."""
    alphabet = string.ascii_uppercase + string.digits
    part1 = ''.join(random.choices(alphabet, k=4))
    part2 = ''.join(random.choices(alphabet, k=4))
    return f"{part1}-{part2}"


class PromoCode(models.Model):
    """Un code promo offre `duration_days` jours d'accès complet à la plateforme, sans paiement,
    aux entreprises qui l'utilisent. La durée est fixée à la génération du code."""
    code = models.CharField(max_length=32, unique=True, default=generate_promo_code, verbose_name="Code")
    duration_days = models.PositiveIntegerField(verbose_name="Durée offerte (jours)")
    note = models.CharField(max_length=255, blank=True, verbose_name="Note / campagne (ex: Lancement bêta)")
    max_redemptions = models.PositiveIntegerField(null=True, blank=True, verbose_name="Nombre d'utilisations max (vide = illimité)")
    is_active = models.BooleanField(default=True, verbose_name="Actif")
    valid_until = models.DateTimeField(null=True, blank=True, verbose_name="Date limite d'utilisation (vide = jamais)")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Créé le")

    def __str__(self):
        return f"{self.code} ({self.duration_days} j)"

    @property
    def redemptions_count(self):
        return self.redemptions.count()

    @property
    def is_redeemable(self):
        if not self.is_active:
            return False
        if self.valid_until and self.valid_until < timezone.now():
            return False
        if self.max_redemptions is not None and self.redemptions_count >= self.max_redemptions:
            return False
        return True

    class Meta:
        verbose_name = "Code promo"
        verbose_name_plural = "Codes promo"
        ordering = ['-created_at']


class PromoCodeRedemption(models.Model):
    """Trace chaque utilisation d'un code promo par une entreprise (une entreprise ne peut
    utiliser un même code qu'une seule fois)."""
    promo_code = models.ForeignKey(PromoCode, on_delete=models.CASCADE, related_name='redemptions', verbose_name="Code promo")
    company = models.ForeignKey(User, on_delete=models.CASCADE, related_name='promo_redemptions', verbose_name="Entreprise")
    redeemed_at = models.DateTimeField(auto_now_add=True, verbose_name="Utilisé le")
    expires_at = models.DateTimeField(verbose_name="Accès offert jusqu'au")

    def __str__(self):
        return f"{self.company.company_name} — {self.promo_code.code}"

    class Meta:
        verbose_name = "Utilisation de code promo"
        verbose_name_plural = "Utilisations de codes promo"
        ordering = ['-redeemed_at']
        constraints = [
            models.UniqueConstraint(fields=['promo_code', 'company'], name='unique_promo_redemption_per_company'),
        ]


def redeem_promo_code(company, code_str):
    """Applique un code promo à l'abonnement de `company`. Retourne (succès: bool, message: str).
    Le nouvel avantage se cumule à la fin de l'accès déjà en cours (essai, autre promo ou paiement)
    s'il est encore valide, sinon il démarre à partir de maintenant."""
    code_str = (code_str or "").strip()
    if not code_str:
        return False, "Veuillez saisir un code promo."

    try:
        promo = PromoCode.objects.get(code__iexact=code_str)
    except PromoCode.DoesNotExist:
        return False, "Ce code promo n'existe pas."

    if not promo.is_redeemable:
        return False, "Ce code promo n'est plus valide."

    if PromoCodeRedemption.objects.filter(promo_code=promo, company=company).exists():
        return False, "Vous avez déjà utilisé ce code promo."

    now = timezone.now()
    subscription, _ = Subscription.objects.get_or_create(company=company)
    base = now
    if subscription is not None:
        current_expiry = subscription.access_expiry_date
        if current_expiry and current_expiry > now:
            base = current_expiry

    expires_at = base + timezone.timedelta(days=promo.duration_days)
    PromoCodeRedemption.objects.create(promo_code=promo, company=company, expires_at=expires_at)

    if not company.is_active:
        company.is_active = True
        company.save(update_fields=['is_active'])

    return True, f"Code promo appliqué : {promo.duration_days} jours offerts (jusqu'au {expires_at.strftime('%d/%m/%Y')})."