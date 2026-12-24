"""
Gestion du catalogue produits.
"""
from ._common import *  # noqa: F401,F403


@require_http_methods(["GET"])
@login_required
def list_products(request):
    user = request.user
    products = user.products.all()
    context = {
        'company_name': user.company_name,
        'company_logo_url': user.logo_url,
        'products': products,
    }
    return render(request, 'product_list.html', context)


@require_http_methods(["POST"])
@login_required
def add_product(request):
    product_id = request.POST.get("product_id")
    name = request.POST.get("name")
    description = request.POST.get("description", "")
    price = request.POST.get("price")
    stock = request.POST.get("stock") or request.POST.get("stock_quantity", 0)
    image = request.FILES.get("image") if hasattr(request, 'FILES') else None

    if not name or price in (None, ""):
        return JsonResponse({"success": False, "error": "name et price requis"}, status=400)

    try:
        price = Decimal(str(price))
    except (ValueError, TypeError, InvalidOperation):
        return JsonResponse({"success": False, "error": "Prix invalide"}, status=400)

    if price < 0:
        return JsonResponse({"success": False, "error": "Le prix ne peut pas être négatif"}, status=400)

    # La devise est celle de l'entreprise, définie une fois à l'inscription :
    # inutile de la redemander à chaque produit
    currency = request.user.default_currency

    try:
        stock_quantity = int(stock) if stock not in (None, "", "0") else 0
    except (ValueError, TypeError):
        return JsonResponse({"success": False, "error": "Quantité en stock invalide"}, status=400)

    if stock_quantity < 0:
        return JsonResponse({"success": False, "error": "La quantité en stock ne peut pas être négative"}, status=400)

    if image:
        if image.size > 5 * 1024 * 1024:
            return JsonResponse({"success": False, "error": "L'image du produit est trop volumineuse (maximum 5 Mo)."}, status=400)
        allowed_extensions = ('.png', '.jpg', '.jpeg', '.webp')
        if not any(image.name.lower().endswith(ext) for ext in allowed_extensions):
            return JsonResponse({"success": False, "error": "Format d'image non supporté. Formats acceptés : PNG, JPG, JPEG, WEBP."}, status=400)

    try:
        if product_id:
            try:
                product = Product.objects.get(id=product_id, company=request.user)
                product.name = name
                product.description = description
                product.price = price
                product.currency = currency
                product.stock_quantity = stock_quantity
                if image:
                    product.image = image
                product.save()
                return JsonResponse({"success": True, "message": "Produit modifié", "product_id": product.id})
            except Product.DoesNotExist:
                return JsonResponse({"success": False, "error": "Produit non trouvé"}, status=404)
        else:
            product = Product.objects.create(
                company=request.user,
                name=name,
                description=description,
                price=price,
                currency=currency,
                stock_quantity=stock_quantity,
                image=image,
            )
            return JsonResponse({"success": True, "message": "Produit créé", "product_id": product.id})
    except Exception as e:
        logger.exception("Erreur lors de l'enregistrement du produit: %s", e)
        err_lower = str(e).lower()
        if any(k in err_lower for k in ("accessdenied", "invalidaccesskey", "signaturedoesnotmatch")):
            msg = "Erreur de stockage distant (Cloudflare R2) : identifiants S3 invalides ou permissions insuffisantes (Object Read & Write requis)."
        elif "nosuchbucket" in err_lower:
            msg = "Erreur de stockage distant (Cloudflare R2) : le bucket spécifié est introuvable."
        elif any(k in err_lower for k in ("ssl", "endpoint", "connection", "nodename")):
            msg = "Erreur de connexion au stockage distant (Cloudflare R2) : impossible de joindre le serveur. Vérifiez l'Account ID et l'endpoint."
        else:
            msg = f"Erreur lors de l'enregistrement du produit : {str(e)}"
        return JsonResponse({"success": False, "error": msg}, status=400)


@require_http_methods(["POST"])
@login_required
def delete_product(request):
    product_id = request.POST.get("product_id")
    if not product_id:
        return JsonResponse({"success": False, "error": "product_id requis"}, status=400)
    
    product = Product.objects.filter(id=product_id, company=request.user).first()
    if not product:
        return JsonResponse({"success": True, "message": "Produit supprimé"})
        
    product.delete()
    return JsonResponse({"success": True, "message": "Produit supprimé"})


import csv, io, re, unicodedata
from decimal import Decimal, InvalidOperation

# ======================================================================
# Import de produits depuis Excel / CSV
# ======================================================================
IMPORT_MAX_BYTES = 2 * 1024 * 1024      # 2 Mo
IMPORT_MAX_ROWS = 2000
IMPORT_HEADERS = ["Nom", "Description", "Prix", "Stock"]

# Noms de colonnes acceptés (comparés sans accents, sans majuscules)
_IMPORT_ALIASES = {
    "name": {"nom", "nom du produit", "produit", "designation", "libelle", "article", "name"},
    "description": {"description", "details", "detail"},
    "price": {"prix", "prix unitaire", "prix de vente", "pu", "price"},
    "stock": {"stock", "quantite", "quantite en stock", "qte", "qte en stock", "quantity"},
}


def _norm(text):
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text).strip().lower()


def _safe_text(value, max_len):
    """Texte nettoyé. Un texte commençant par = + - @ pourrait être pris pour une formule
    si le produit est un jour réexporté vers Excel : on le neutralise avec une apostrophe."""
    text = "" if value is None else str(value).strip()
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    if text and text[0] in "=+-@":
        text = "\u2019" + text            # apostrophe typographique : reste dans la cellule, jamais lue comme formule
    return text[:max_len]


def _parse_price(value):
    if value is None or str(value).strip() == "":
        raise ValueError("prix manquant")
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        price = Decimal(str(value))
    else:
        raw = re.sub(r"(?i)(fcfa|xof|cfa|eur|usd|€|\$|f)", "", str(value))
        raw = raw.replace("\u00a0", "").replace("\u202f", "").replace(" ", "")
        if "," in raw and "." in raw:
            # le dernier séparateur est la virgule décimale ; l'autre sépare les milliers
            if raw.rfind(",") > raw.rfind("."):
                raw = raw.replace(".", "").replace(",", ".")
            else:
                raw = raw.replace(",", "")
        elif raw.count(",") == 1 and re.fullmatch(r"\d{1,3},\d{3}", raw):
            raw = raw.replace(",", "")          # "1,500" : séparateur de milliers
        elif raw.count(".") >= 1 and re.fullmatch(r"\d{1,3}(\.\d{3})+", raw):
            raw = raw.replace(".", "")          # "1.500" ou "1.250.000" : milliers
        else:
            raw = raw.replace(",", ".")
        price = Decimal(raw)
    if not price.is_finite() or price < 0:
        raise ValueError("prix négatif ou invalide")
    if price >= Decimal("100000000"):
        raise ValueError("prix trop élevé")
    return price.quantize(Decimal("0.01"))


def _parse_stock(value):
    if value is None or str(value).strip() == "":
        return 0
    raw = str(value).replace("\u00a0", "").replace("\u202f", "").replace(" ", "").replace(",", ".")
    number = Decimal(raw)
    if not number.is_finite() or number < 0 or number != number.to_integral_value():
        raise ValueError("stock invalide (nombre entier positif attendu)")
    if number > 2_000_000_000:
        raise ValueError("stock trop élevé")
    return int(number)


def _read_rows(uploaded):
    """Renvoie la liste des lignes (listes de cellules) du fichier xlsx ou csv."""
    name = (uploaded.name or "").lower()
    data = uploaded.read()
    if len(data) > IMPORT_MAX_BYTES:
        raise ValueError("Fichier trop volumineux (maximum 2 Mo).")
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise ValueError("Impossible de lire ce fichier Excel. Utilisez le format .xlsx (ou .csv).")
        ws = wb.worksheets[0]
        rows = []
        for row in ws.iter_rows(values_only=True):
            rows.append(list(row))
            if len(rows) > IMPORT_MAX_ROWS + 5:
                break
        wb.close()
        return rows
    if name.endswith(".csv"):
        text = None
        for enc in ("utf-8-sig", "cp1252"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("Encodage du fichier CSV non reconnu.")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t")
        except csv.Error:
            dialect = csv.excel
        return [list(r) for r in csv.reader(io.StringIO(text), dialect)]
    raise ValueError("Format non supporté. Envoyez un fichier .xlsx ou .csv.")


def _analyse_import(uploaded):
    """Lit le fichier et renvoie (lignes_valides, erreurs). Rien n'est enregistré ici."""
    rows = _read_rows(uploaded)
    # ligne d'en-tête = première ligne non vide
    header_idx = next((i for i, r in enumerate(rows) if any(c not in (None, "") for c in r)), None)
    if header_idx is None:
        raise ValueError("Le fichier est vide.")
    cols = {}
    for idx, cell in enumerate(rows[header_idx]):
        key = _norm(cell)
        for field, aliases in _IMPORT_ALIASES.items():
            if key in aliases and field not in cols:
                cols[field] = idx
    missing = [label for field, label in (("name", "Nom"), ("price", "Prix")) if field not in cols]
    if missing:
        raise ValueError("Colonne obligatoire introuvable : " + ", ".join(missing) +
                         ". Utilisez le modèle fourni.")

    def cell(row, field):
        i = cols.get(field)
        return row[i] if i is not None and i < len(row) else None

    valid, errors, seen = [], [], {}
    body = rows[header_idx + 1:]
    count = 0
    for offset, row in enumerate(body):
        line_no = header_idx + 2 + offset      # numéro de ligne tel qu'affiché dans Excel
        if not any(c not in (None, "") and str(c).strip() != "" for c in row):
            continue                           # ligne vide
        count += 1
        if count > IMPORT_MAX_ROWS:
            raise ValueError("Trop de lignes : maximum %d produits par import." % IMPORT_MAX_ROWS)
        name = _safe_text(cell(row, "name"), 255)
        if not name:
            errors.append({"line": line_no, "name": "", "error": "nom manquant (ou formule Excel, non importée)"})
            continue
        try:
            price = _parse_price(cell(row, "price"))
        except (ValueError, InvalidOperation):
            errors.append({"line": line_no, "name": name, "error": "prix invalide"})
            continue
        try:
            stock = _parse_stock(cell(row, "stock"))
        except (ValueError, InvalidOperation) as exc:
            errors.append({"line": line_no, "name": name, "error": str(exc) if "stock" in str(exc) else "stock invalide"})
            continue
        key = name.lower()
        item = {"line": line_no, "name": name, "description": _safe_text(cell(row, "description"), 2000),
                "price": price, "stock": stock}
        if key in seen:                       # doublon dans le fichier : la dernière ligne gagne
            valid[seen[key]] = item
            continue
        seen[key] = len(valid)
        valid.append(item)
    return valid, errors


@require_http_methods(["GET"])
@login_required
def product_import_template(request):
    """Modèle Excel prêt à remplir."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Produits"
    ws.append(IMPORT_HEADERS)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="08244B")
    ws.append(["Savon de Marseille 200g", "Carton de 12 pièces", 1500, 40])
    ws.append(["Huile végétale 1L", "", 2500, 25])
    for col, width in zip("ABCD", (34, 40, 14, 12)):
        ws.column_dimensions[col].width = width
    buf = io.BytesIO()
    wb.save(buf)
    response = HttpResponse(buf.getvalue(),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = 'attachment; filename="modele-import-produits.xlsx"'
    return response


@require_http_methods(["POST"])
@login_required
def import_products(request):
    """Deux temps : action=preview (analyse, n'enregistre rien) puis action=confirm
    (enregistre). Un produit déjà existant (même nom) est mis à jour : prix et stock."""
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return JsonResponse({"success": False, "error": "Aucun fichier envoyé."}, status=400)
    action = request.POST.get("action", "preview")
    try:
        valid, errors = _analyse_import(uploaded)
    except ValueError as exc:
        return JsonResponse({"success": False, "error": str(exc)}, status=400)
    except Exception:
        logger.exception("Import produits : erreur inattendue")
        return JsonResponse({"success": False, "error": "Fichier illisible. Utilisez le modèle fourni."}, status=400)

    existing = {p.name.lower(): p for p in request.user.products.all()}
    to_create = [v for v in valid if v["name"].lower() not in existing]
    to_update = [v for v in valid if v["name"].lower() in existing]

    if action != "confirm":
        return JsonResponse({
            "success": True,
            "create_count": len(to_create),
            "update_count": len(to_update),
            "error_count": len(errors),
            "errors": errors[:50],
            "sample": [{"name": v["name"], "price": str(v["price"]), "stock": v["stock"],
                        "status": "mise à jour" if v["name"].lower() in existing else "nouveau"}
                       for v in valid[:8]],
        })

    if not valid:
        return JsonResponse({"success": False, "error": "Aucune ligne valide à importer."}, status=400)

    currency = request.user.default_currency
    with transaction.atomic():
        for v in to_update:
            p = existing[v["name"].lower()]
            p.price = v["price"]
            p.stock_quantity = v["stock"]
            if v["description"]:
                p.description = v["description"]
            p.save(update_fields=["price", "stock_quantity", "description"])
        Product.objects.bulk_create([
            Product(company=request.user, name=v["name"], description=v["description"],
                    price=v["price"], currency=currency, stock_quantity=v["stock"])
            for v in to_create
        ])
    return JsonResponse({
        "success": True,
        "message": "%d produit(s) créé(s), %d mis à jour." % (len(to_create), len(to_update)),
        "error_count": len(errors),
    })
