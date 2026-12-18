"""Explainable spare-part matching using exact, fuzzy, and TF-IDF signals.

Similar names are evidence of a possible listing, not proof that two
components are interchangeable.
"""

import re

from rapidfuzz import fuzz
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from backend.utils import haversine_km

TIER_ORDER = {"exact": 0, "probable": 1, "possible": 2}
EXACT_NAME_RATIO = 96
PROBABLE_SCORE = 72
POSSIBLE_SCORE = 50
TEXT_KEYS = ("part_name", "part_number", "manufacturer", "category", "description", "specifications")
_UNIT = re.compile(r"(\d+(?:\.\d+)?)\s?(mm|cm|kw|hp|v|vac|vdc|a|hz|rpm|bar|micron|ppr)\b", re.I)
_CODE = re.compile(r"\b(\d{4,6})\b(?:\s?(mm|cm|kw|hp|v|vac|vdc|a|hz|rpm|bar|micron|ppr))?", re.I)
_ALNUM = re.compile(r"[^A-Z0-9]")


def norm_part_number(value):
    return _ALNUM.sub("", (value or "").upper())


def soften(value):
    text = (value or "").casefold().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def inferred_codes(text):
    codes = []
    for match in _CODE.finditer(text or ""):
        if match.group(2):
            continue
        codes.append(match.group(1))
    return codes


def identifiers(explicit, name):
    cleaned = norm_part_number(explicit)
    if cleaned:
        return [cleaned], True
    return [norm_part_number(code) for code in inferred_codes(name)], False


def is_family(left, right):
    if not left or not right or left == right:
        return False
    short, long = (left, right) if len(left) <= len(right) else (right, left)
    if len(short) < 4 or not long.startswith(short):
        return False
    extra = long[len(short):]
    return bool(re.search(r"[A-Z]", extra))


def name_signals(left, right):
    a, b = soften(left), soften(right)
    if not a or not b:
        return 0.0, 0.0
    ratio = float(fuzz.ratio(a, b))
    loose = max(float(fuzz.token_set_ratio(a, b)), float(fuzz.partial_ratio(a, b)))
    return ratio, loose


def unit_map(text):
    found = {}
    for number, unit in _UNIT.findall(text or ""):
        found.setdefault(unit.lower(), set()).add(number)
    return found


def spec_conflict(query_text, item_text):
    left, right = unit_map(query_text), unit_map(item_text)
    conflicts = []
    for unit, values in left.items():
        other = right.get(unit)
        if other and values.isdisjoint(other):
            conflicts.append(unit)
    return conflicts


def document_text(record):
    text = " ".join(str(record.get(key) or "") for key in TEXT_KEYS)
    text = re.sub(r"\s+", " ", text).strip()
    return text or "empty"


def query_has_text(query):
    return any(str(query.get(key) or "").strip() for key in ("part_name", "part_number", "manufacturer", "description", "specifications", "category"))


def distance_km(origin, item):
    if not origin:
        return None
    lat, lng = origin
    item_lat, item_lng = item.get("latitude"), item.get("longitude")
    if None in (lat, lng, item_lat, item_lng):
        return None
    try:
        return haversine_km(lat, lng, item_lat, item_lng)
    except (TypeError, ValueError):
        return None


def proximity_bonus(distance):
    if distance is None:
        return 0
    if distance <= 15:
        return 4
    if distance <= 40:
        return 2.5
    if distance <= 100:
        return 1
    return 0


def item_to_dict(item):
    owner = item.owner
    latitude = item.latitude if item.latitude is not None else getattr(owner, "latitude", None)
    longitude = item.longitude if item.longitude is not None else getattr(owner, "longitude", None)
    return {
        "inventory_id": item.id,
        "owner_id": item.owner_id,
        "supplier_name": owner.business_name if owner else "Unknown business",
        "supplier_type": owner.business_type if owner else "",
        "supplier_city": owner.city if owner else "",
        "supplier_area": owner.industrial_area if owner else "",
        "supplier_phone": owner.phone if owner else "",
        "is_demo": bool(owner and owner.is_demo),
        "part_name": item.part_name,
        "part_number": item.part_number or "",
        "manufacturer": item.manufacturer or "",
        "category": item.category or "",
        "description": item.description or "",
        "specifications": item.specifications or "",
        "quantity": item.quantity,
        "condition": item.condition,
        "price": float(item.price or 0),
        "location": item.location or "",
        "latitude": latitude,
        "longitude": longitude,
        "is_available": bool(item.is_available),
        "image_path": item.image_path or "",
    }


def rank_matches(query, items, origin=None, exclude_owner_id=None, quantity_required=None, require_available=True):
    if not query_has_text(query):
        return []
    required_qty = quantity_required if quantity_required is not None else int(query.get("quantity") or 0)
    candidates = []
    for item in items:
        if exclude_owner_id and item.get("owner_id") == exclude_owner_id:
            continue
        available = bool(item.get("is_available", True)) and int(item.get("quantity") or 0) > 0
        if require_available and not available:
            continue
        candidates.append(item)
    if not candidates:
        return []

    documents = [document_text(query)] + [document_text(item) for item in candidates]
    similarities = [0.0] * len(candidates)
    try:
        matrix = TfidfVectorizer(ngram_range=(1, 2), min_df=1).fit_transform(documents)
        if matrix.shape[1]:
            similarities = cosine_similarity(matrix[0:1], matrix[1:]).flatten().tolist()
    except ValueError:
        similarities = [0.0] * len(candidates)

    query_ids, query_explicit = identifiers(query.get("part_number"), query.get("part_name"))
    query_specs = f"{query.get('specifications') or ''} {query.get('description') or ''}"
    results = []
    for item, tfidf in zip(candidates, similarities):
        scored = score_item(query, item, float(tfidf), query_ids, query_explicit, query_specs, origin, required_qty)
        if scored:
            results.append(scored)
    results.sort(key=lambda row: (TIER_ORDER[row["tier"]], -row["sort_score"], row["distance_km"] if row["distance_km"] is not None else 10**9))
    return results


def score_item(query, item, tfidf, query_ids, query_explicit, query_specs, origin, required_qty):
    item_ids, item_explicit = identifiers(item.get("part_number"), item.get("part_name"))
    ratio, loose = name_signals(query.get("part_name"), item.get("part_name"))
    name_score = (0.45 * ratio) + (0.55 * loose) if (ratio or loose) else 0
    manufacturer_score, _ = name_signals(query.get("manufacturer"), item.get("manufacturer"))
    if query.get("manufacturer") and item.get("manufacturer"):
        manufacturer_score = max(manufacturer_score, float(fuzz.token_set_ratio(soften(query.get("manufacturer")), soften(item.get("manufacturer")))))
    else:
        manufacturer_score = 0
    category_score, _ = name_signals(query.get("category"), item.get("category"))
    if not query.get("category") or not item.get("category"):
        category_score = 0

    exact_ids = [code for code in query_ids if code and code in item_ids]
    family = False
    if not exact_ids:
        family = any(is_family(left, right) for left in query_ids for right in item_ids if left and right)
    part_score = 100 if exact_ids else 78 if family else 0
    if not exact_ids and not family and query_ids and item_ids:
        part_score = max(float(fuzz.ratio(left, right)) for left in query_ids for right in item_ids)

    item_specs = f"{item.get('specifications') or ''} {item.get('description') or ''}"
    conflicts = spec_conflict(query_specs, item_specs)
    spec_score = 100.0 if query_specs.strip() and item_specs.strip() and not conflicts else 40.0 if conflicts else 0.0
    if query_specs.strip() and item_specs.strip() and not conflicts:
        overlap_ratio, overlap_loose = name_signals(query_specs, item_specs)
        spec_score = max(spec_score, (0.5 * overlap_ratio) + (0.5 * overlap_loose))

    warnings = []
    reasons = []
    tier = None
    if exact_ids:
        tier = "exact"
        shown = exact_ids[0]
        reasons.append(f"Exact part number match on {shown}.")
        score = 96
        if manufacturer_score >= 90:
            score = 100
            reasons.append(f"Manufacturer matches ({item.get('manufacturer')}).")
        elif query.get("manufacturer") and item.get("manufacturer"):
            warnings.append("Manufacturer differs. The same catalogue number from another maker still needs verification.")
        elif item.get("manufacturer"):
            reasons.append(f"Listed manufacturer: {item.get('manufacturer')}.")
        if not query_explicit or not item_explicit:
            reasons.append("The catalogue number appears in the part name as well as the record.")
    elif ratio >= EXACT_NAME_RATIO and (manufacturer_score >= 90 or not query.get("manufacturer")) and not (query_ids and item_ids and not exact_ids):
        tier = "exact"
        score = 90
        reasons.append("Part name matches closely.")
        if manufacturer_score >= 90:
            reasons.append(f"Manufacturer matches ({item.get('manufacturer')}).")
    else:
        score = (
            name_score * 0.42
            + (tfidf * 100) * 0.24
            + part_score * 0.16
            + manufacturer_score * 0.08
            + category_score * 0.05
            + spec_score * 0.05
        )
        query_numbers = set(inferred_codes(query.get("part_name"))) | set(query_ids)
        item_numbers = set(inferred_codes(item.get("part_name"))) | set(item_ids)
        if query_numbers and item_numbers and query_numbers.isdisjoint(item_numbers) and not family and not exact_ids:
            score -= 14
            warnings.append("Identifying numbers on the request were not found on this part.")
        elif query_numbers and not item_numbers:
            if loose >= 80 and ratio >= 55:
                score -= 6
                score = max(score, 58)
            else:
                score -= 12
            warnings.append("This listing does not show the identifying number from the request. Specifications need verification.")
        if query.get("category") and item.get("category") and category_score < 50:
            score -= 8
        if conflicts:
            score -= 8
        if family and name_score >= 55:
            score = max(score, 76)
            reasons.append("Part number belongs to the same family, but the suffix can change sealing, clearance, or revision.")
        if name_score >= 70 or tfidf >= 0.45:
            reasons.append("High text similarity between the request and this listing.")
        elif tfidf >= 0.25 or name_score >= 55:
            reasons.append("Some wording overlaps with the requested part.")
        if category_score >= 90:
            reasons.append(f"Same category ({item.get('category')}).")
        if manufacturer_score >= 90:
            reasons.append(f"Manufacturer matches ({item.get('manufacturer')}).")
        elif query.get("manufacturer") and item.get("manufacturer"):
            warnings.append("Manufacturer differs.")
        if score >= PROBABLE_SCORE:
            tier = "probable"
        elif score >= POSSIBLE_SCORE:
            tier = "possible"
        else:
            return None

    if tier != "exact":
        warnings.append("Similar names do not mean these components are interchangeable.")
    if tier == "possible":
        reasons.append("Possible match; specifications need verification.")
    if conflicts:
        warnings.append("Technical specifications differ (" + ", ".join(conflicts) + "). Do not treat this as a fit without engineering verification.")
    if item.get("condition") and item.get("condition") != "New":
        warnings.append(f"Condition is {item.get('condition')}. Confirm it is acceptable for this duty.")
    if required_qty and int(item.get("quantity") or 0) < int(required_qty):
        warnings.append(f"Available quantity ({item.get('quantity')}) is below the requested quantity ({required_qty}).")
    if tier == "exact":
        warnings.append("Confirm the suffix, revision, and physical dimensions before fitting.")
    if not item.get("is_available", True) or int(item.get("quantity") or 0) <= 0:
        warnings.append("This listing is currently unavailable.")

    distance = distance_km(origin, item)
    if distance is not None:
        reasons.append(f"About {distance:.1f} km from the delivery location.")

    if not reasons:
        reasons.append("Ranked from the combined part number, name, and specification signals.")
    reasons.append("The match score explains why this listing was retrieved. It is not an interchange approval.")

    result = dict(item)
    result.update({
        "score": round(max(0, min(score, 100)), 1),
        "sort_score": round(max(0, min(score, 100)) + proximity_bonus(distance), 2),
        "tier": tier,
        "explanation": " ".join(reasons),
        "warnings": warnings,
        "distance_km": round(distance, 1) if distance is not None else None,
        "components": {
            "name": round(name_score, 1),
            "part_number": round(part_score, 1),
            "tfidf": round(tfidf * 100, 1),
            "manufacturer": round(manufacturer_score, 1),
            "category": round(category_score, 1),
            "spec": round(spec_score, 1),
        },
    })
    return result
