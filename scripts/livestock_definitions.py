"""The Livestock Registry's configuration, in one readable place.

`scripts/build_seed_sql.py` turns this into the seed SQL under
livestock-extension/.../meta_data/. Edit here, regenerate, commit both.

The livestock department's registry: the animals, the veterinarians who
vaccinate and treat them, and what happens to the animals. It assumes no
country: every coded field names a Master Data list (the LIVESTOCK_* lists of
the country pack's agriculture domain, openg2p-data packs/<country>/domains/
agriculture), and locations are units of the country's own geography.

Two entity registers, each kept through change requests approved in AWE:
  * Animal: one record per animal, with its owner (the Farmer Registry's Farmer
    ID, the owner's national ID alongside). The owner held here is
    authoritative: a sale changes it through a change request.
  * Veterinarian: the vets and animal health workers who vaccinate and treat.
One activity register:
  * LivestockEvent: births, vaccinations, treatments, sales and deaths, each an
    append-only activity whose context and subject is the animal.

Labels are plain English, shown as written (a label with no translation is
displayed as is).
"""

import re


# ------------------------------------------------------------------ register IDs

ANIMAL = "15d00000-0000-4000-8000-0000000d0001"
VETERINARIAN = "15d00000-0000-4000-8000-0000000d0002"
EVENTS = "15d00000-0000-4000-8000-0000000d0010"
ANIMAL_INTAKE = "15d00000-0000-4000-8000-0000000d0011"
VETERINARIAN_INTAKE = "15d00000-0000-4000-8000-0000000d0012"

REGISTERS = [
    # register_id, mnemonic, subject, description, master, rank, purpose, generates ID, dedup
    {"register_id": ANIMAL, "register_mnemonic": "Animal", "register_subject": "Animals",
     "register_description": "Animals: identity, description, origin, owner and where they are kept",
     "master_register_id": None, "register_rank": 1, "register_purpose": "REGISTER",
     "functional_id_generation_required": True, "dedup_is_enabled": True, "dedup_threshold_score": 70},
    {"register_id": VETERINARIAN, "register_mnemonic": "Veterinarian", "register_subject": "Veterinarians",
     "register_description": "Veterinarians and animal health workers who vaccinate and treat animals",
     "master_register_id": None, "register_rank": 2, "register_purpose": "REGISTER",
     "functional_id_generation_required": True, "dedup_is_enabled": True, "dedup_threshold_score": 70},
    {"register_id": EVENTS, "register_mnemonic": "LivestockEvent", "register_subject": "Livestock events",
     "register_description": "Births, vaccinations, treatments, sales and deaths, by animal",
     "master_register_id": None, "register_rank": 30, "register_purpose": "ACTIVITY",
     "functional_id_generation_required": False, "dedup_is_enabled": False, "dedup_threshold_score": 0},
]

# ----------------------------------------------------------- widget helpers


def _api_list(list_code: str) -> dict:
    """A Master Data list, read live by the dropdown."""
    return {"type": "api", "method": "POST", "params": {"attribute_id": list_code}, "service": "attributes",
            "endpoint": "values", "labelKey": "value_display", "valueKey": "value_id"}


_YES_NO = {"type": "static", "options": [{"label": "Yes", "value": True}, {"label": "No", "value": False}]}


def _widget(kind, register, field, label, required=False, readonly=False, **extra) -> dict:
    return {"widget": kind, "widget-id": field, "widget-type": "input", "widget-label": label,
            "widget-readonly": readonly, "widget-required": required,
            "widget-data-path": f"{register}.{field}", **extra}


def text(register, field, label, required=False, readonly=False, **extra):
    return _widget("text", register, field, label, required, readonly, **extra)


def number(register, field, label, required=False, **extra):
    return _widget("number", register, field, label, required, **extra)


def select(register, field, label, list_code, required=False):
    return _widget("select", register, field, label, required, **{"widget-data-source": _api_list(list_code)})


def yes_no(register, field, label):
    return _widget("select", register, field, label, **{"widget-data-source": _YES_NO})


def date(register, field, label, required=False, past_only=True):
    fmt = {"dateFormat": "DD/MM/YYYY", **({"dateConstraint": "past-only"} if past_only else {})}
    extra = {"widget-data-format": fmt}
    if past_only:
        extra["widget-data-options"] = {"maxDate": "today", "minDate": "1900-01-01"}
    return _widget("date", register, field, label, required, **extra)


def geo(register, widget_id, label, required=False):
    return {"widget": "geo-hierarchy", "widget-id": widget_id, "widget-type": "input", "widget-label": label,
            "widget-required": required,
            "widget-data-path": {"value": f"{register}.geo_lowest_level_value_id",
                                 "hierarchy": f"{register}.geo_code_hierarchy_json"},
            "widget-geo-layout": {"columnSpan": 1},
            "widget-data-source": {"type": "api", "method": "POST", "service": "master-data",
                                   "levelsEndpoint": "get-all-g2p-geo-levels", "valuesEndpoint": "geo-level-values"}}


def document(register, key, label, required=False):
    # The staff portal files an uploaded document under its label and finds it again
    # under the label in snake case, so that must be the widget's key, or the document
    # never shows on the record or in its change request.
    snake = re.sub(r"[^a-z0-9]+", "_", label.strip().lower()).strip("_")
    if snake != key:
        raise ValueError(f"document {key!r}: its label {label!r} must read as the key ({snake!r})")
    return {"widget": "file", "widget-id": key, "widget-type": "input", "widget-label": label,
            "widget-required": required, "widget-data-path": f"{register}.documents.{key}",
            "widget-data-options": {"accept": ".pdf,.jpg,.jpeg,.png", "maxSize": 5242880}}


def panel(panel_id, widgets, title=None, **extra):
    p = {"widgets": widgets, "panel-id": panel_id, "panel-orientation": "vertical", **extra}
    if title:
        p["panel-title"] = title
    return p


def section_schema(section_key, title, panels, **extra):
    schema = {"panels": [{"panels": panels, "panel-id": f"{section_key}_main", "panel-orientation": "horizontal"}],
              "section-id": section_key, "section-title": title}
    # "section-editable": true makes every widget of the section editable in the
    # staff portal, overriding a widget's "widget-readonly": true. A section with a
    # read-only widget (a generated ID) leaves it out, so each widget's own setting
    # holds. Not false: the staff API refuses change requests for a section marked
    # "section-editable": false.
    if not any(w.get("widget-readonly") for p in panels for w in p.get("widgets", [])):
        schema["section-editable"] = True
    schema.update(extra)
    return schema


def header_schema(register, key, title, name_color):
    return {"panels": [{"panels": [{"widgets": [{
        "widget": "header-section", "widget-id": "registry-header", "widget-type": "group",
        "widget-data-path": {k: f"{register}.{field}" for k, field in {
            "name": "record_name", "image": "record_image_document_id", "status": "record_status",
            "imageUrl": "record_image_url", "createdAt": "created_at", "createdBy": "created_by",
            "functionalId": "functional_record_id", "statusReason": "record_status_reason",
            "lastApprovedAt": "last_approved_at", "lastApprovedBy": "last_approved_by"}.items()},
        "widget-data-format": {"imageSize": 120, "nameColor": name_color,
                               "statusColors": {"active": "#16A34A", "archived": "#6B7280", "inactive": "#D97706"}},
        "widget-field-config": {"status": {"data-source": {"type": "static", "options": [
            {"label": "ACTIVE", "value": "ACTIVE"}, {"label": "INACTIVE", "value": "INACTIVE"},
            {"label": "ARCHIVED", "value": "ARCHIVED"}]}}}}],
        "panel-id": f"{key}_header_inside_panel", "panel-orientation": "vertical"}],
        "panel-id": f"{key}_header_outside_panel", "panel-orientation": "horizontal"}],
        "section-id": f"{key}_header", "section-title": title, "section-editable": True}


# The theme's deep accent (g2p_registry_theme_values.sql), for the record names.
NAME_COLOR = "#8A3A0C"

_ID_PATTERN = {"pattern": "^[A-Za-z0-9-]{3,64}$", "patternMessage": "Letters, digits and hyphens"}
_PHONE = {"pattern": "^\\+?[0-9 ]{7,20}$", "patternMessage": "Enter a phone number, e.g. +251911000000"}
_EMAIL = {"pattern": "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", "patternMessage": "Enter an email address"}

A, V = ANIMAL, VETERINARIAN

# ------------------------------------------------------------------ sections
# Per entity register: section_id, mnemonic, the register its data is in, list or
# not, description, UI schema. Both registers' sections are single records (no
# list sections).

ANIMAL_SECTIONS = [
    {"section_id": "animal_header_section", "section_mnemonic": "animal_header", "section_register_id": A,
     "is_list": False, "section_description": "Animal ID, name and record status",
     "section_ui_schema": header_schema(A, "animal", "Animal", NAME_COLOR)},
    {"section_id": "animal_identity_section", "section_mnemonic": "animal_identity", "section_register_id": A,
     "is_list": False,
     "section_description": "Animal ID, ear tag, species, breed, sex, date of birth and markings",
     "section_ui_schema": section_schema("animal_identity", "Identity and description", [
         panel("animal_id_panel", [
             text(A, "functional_record_id", "Animal ID", readonly=True),
             text(A, "ear_tag_number", "Ear tag number", **{"widget-data-validation": _ID_PATTERN}),
             text(A, "colour_markings", "Colour and markings"),
         ]),
         panel("animal_kind_panel", [
             select(A, "species", "Species", "LIVESTOCK_TYPE", required=True),
             select(A, "breed", "Breed type", "LIVESTOCK_BREED"),
             text(A, "breed_name", "Breed (e.g. Boran, Horro)"),
         ]),
         panel("animal_birth_panel", [
             select(A, "sex", "Sex", "LIVESTOCK_SEX", required=True),
             date(A, "date_of_birth", "Date of birth", required=True),
             yes_no(A, "birth_date_estimated", "Date of birth estimated"),
         ]),
     ])},
    {"section_id": "animal_origin_section", "section_mnemonic": "animal_origin", "section_register_id": A,
     "is_list": False, "section_description": "The animal's mother, and how and when the owner acquired it",
     "section_ui_schema": section_schema("animal_origin", "Origin", [
         panel("animal_dam_panel", [
             text(A, "dam_id", "Mother (Animal ID)", **{"widget-data-validation": _ID_PATTERN}),
         ]),
         panel("animal_acquisition_panel", [
             select(A, "acquisition", "How it was acquired", "LIVESTOCK_ACQUISITION"),
             date(A, "acquired_on", "Acquired on"),
         ]),
     ])},
    {"section_id": "animal_owner_section", "section_mnemonic": "animal_owner", "section_register_id": A,
     "is_list": False,
     "section_description": "The owner (Farmer ID and national ID) and the area where the animal is kept",
     "section_ui_schema": section_schema("animal_owner", "Owner and location", [
         panel("animal_owner_panel", [
             text(A, "owner_farmer_id", "Owner's Farmer ID", required=True,
                  **{"widget-data-validation": _ID_PATTERN}),
             text(A, "owner_national_id", "Owner's national ID", required=True,
                  **{"widget-data-validation": _ID_PATTERN}),
         ], **{"panel-column-span": 1}),
         panel("animal_area_panel", [geo(A, "animal_kept_area", "Where it is kept", required=True)],
               **{"panel-column-span": 1}),
     ])},
    {"section_id": "animal_documents_section", "section_mnemonic": "animal_documents", "section_register_id": A,
     "is_list": False, "section_description": "A photo of the animal and proof of ownership",
     "section_ui_schema": section_schema("animal_documents", "Documents", [
         panel("animal_documents_panel", [
             document(A, "photo_of_the_animal", "Photo of the animal"),
             document(A, "proof_of_ownership", "Proof of ownership"),
         ]),
     ], **{"section-column-span": 3})},
]

VETERINARIAN_SECTIONS = [
    {"section_id": "vet_header_section", "section_mnemonic": "vet_header", "section_register_id": V,
     "is_list": False, "section_description": "Name, Vet ID and record status",
     "section_ui_schema": header_schema(V, "vet", "Veterinarian", NAME_COLOR)},
    {"section_id": "vet_personal_section", "section_mnemonic": "vet_personal", "section_register_id": V,
     "is_list": False, "section_description": "Vet ID, name, gender, date of birth and national ID",
     "section_ui_schema": section_schema("vet_personal", "Personal details", [
         panel("vet_identity_panel", [
             text(V, "functional_record_id", "Vet ID", readonly=True),
             text(V, "foundational_id", "National ID"),
         ]),
         panel("vet_name_panel", [
             text(V, "first_name", "First name", required=True),
             text(V, "middle_name", "Middle name"),
             text(V, "last_name", "Last name", required=True),
         ]),
         panel("vet_person_panel", [
             select(V, "gender", "Gender", "GENDER", required=True),
             date(V, "birth_date", "Date of birth"),
         ]),
     ])},
    {"section_id": "vet_practice_section", "section_mnemonic": "vet_practice", "section_register_id": V,
     "is_list": False,
     "section_description": "Cadre, licence, employer, service point and the area served",
     "section_ui_schema": section_schema("vet_practice", "Practice", [
         panel("vet_cadre_panel", [
             select(V, "cadre", "Cadre", "LIVESTOCK_VET_CADRE", required=True),
             text(V, "license_number", "Licence number"),
         ], **{"panel-column-span": 1}),
         panel("vet_employer_panel", [
             select(V, "employer_type", "Employer type", "LIVESTOCK_VET_EMPLOYER"),
             text(V, "employer_name", "Employer"),
             text(V, "service_point_name", "Clinic or animal health post"),
         ], **{"panel-column-span": 1}),
         panel("vet_area_panel", [geo(V, "vet_service_area", "Area served", required=True)],
               **{"panel-column-span": 1}),
     ])},
    {"section_id": "vet_contact_section", "section_mnemonic": "vet_contact", "section_register_id": V,
     "is_list": False, "section_description": "Mobile number and email",
     "section_ui_schema": section_schema("vet_contact", "Contact", [
         panel("vet_contact_panel", [
             text(V, "mobile_number", "Mobile number", required=True, **{"widget-data-validation": _PHONE}),
             text(V, "email", "Email", **{"widget-data-validation": _EMAIL}),
         ]),
     ])},
]

# Per entity register: everything build_seed_sql.py writes for it.
ENTITY_REGISTERS = [
    {
        "register_id": ANIMAL,
        "file": "20_animal_register.sql",
        "sections": ANIMAL_SECTIONS,
        # Register tabs, in order: (tab_id, text, order, [section_id ...]). The
        # platform stores the tab_id as the label (a translation key); the text
        # becomes its English translation.
        "tabs": [
            ("animal_profile_tab", "Animal", 0,
             ["animal_header_section", "animal_identity_section", "animal_origin_section"]),
            ("animal_owner_tab", "Owner and location", 10, ["animal_owner_section"]),
            ("animal_documents_tab", "Documents", 20, ["animal_documents_section"]),
        ],
        # Registering a new animal: the staff intake form, approved in AWE.
        "intake": {
            "form_id": ANIMAL_INTAKE, "form_mnemonic": "animal_intake_form", "form_label": "Animal Intake Form", "tab_label": "New animal",
            "form_description": "Registers a new animal. The Animal ID is generated on approval.",
            "tab_id": "animal_intake_tab",
            "sections": ["animal_identity_section", "animal_origin_section", "animal_owner_section",
                         "animal_documents_section"],
        },
        "search_results": [
            ("functional_record_id", "Animal ID"), ("record_name", "Animal"), ("ear_tag_number", "Ear tag"),
            ("species", "Species"), ("sex", "Sex"), ("date_of_birth", "Born"),
            ("owner_farmer_id", "Owner"), ("geo_lowest_level_value_id", "Area"),
        ],
        "filters": [
            ("functional_record_id", "Animal ID", "text"), ("ear_tag_number", "Ear tag", "text"),
            ("owner_farmer_id", "Owner's Farmer ID", "text"), ("owner_national_id", "Owner's national ID", "text"),
            ("species", "Species", "text"), ("sex", "Sex", "text"),
            ("geo_lowest_level_value_id", "Area", "text"),
        ],
        # A likely duplicate is the same ear tag; the rest only add weight.
        "deduplicate": [
            {"field_name": "ear_tag_number", "match_type": "exact", "weight": 0.7},
            {"field_name": "owner_farmer_id", "match_type": "exact", "weight": 0.1},
            {"field_name": "species", "match_type": "exact", "weight": 0.1},
            {"field_name": "date_of_birth", "match_type": "exact", "weight": 0.1},
        ],
        "awe_policies": [
            ("15d00000-0000-4000-8000-0000000d0031", "REGISTER", "", "registry.change_request",
             "registry.change_request.animal"),
            ("15d00000-0000-4000-8000-0000000d0032", "INTAKE_FORM", ANIMAL_INTAKE, "registry.intake_form",
             "registry.intake_form.animal"),
        ],
    },
    {
        "register_id": VETERINARIAN,
        "file": "30_veterinarian_register.sql",
        "sections": VETERINARIAN_SECTIONS,
        "tabs": [
            ("vet_profile_tab", "Profile", 0, ["vet_header_section", "vet_personal_section", "vet_contact_section"]),
            ("vet_practice_tab", "Practice", 10, ["vet_practice_section"]),
        ],
        "intake": {
            "form_id": VETERINARIAN_INTAKE, "form_mnemonic": "veterinarian_intake_form", "form_label": "Veterinarian Intake Form",
            "tab_label": "New veterinarian",
            "form_description": "Registers a veterinarian or animal health worker. "
                                "The Vet ID is generated on approval.",
            "tab_id": "vet_intake_tab",
            "sections": ["vet_personal_section", "vet_contact_section", "vet_practice_section"],
        },
        "search_results": [
            ("functional_record_id", "Vet ID"), ("record_name", "Name"), ("cadre", "Cadre"),
            ("service_point_name", "Clinic or post"), ("geo_lowest_level_value_id", "Area served"),
            ("mobile_number", "Mobile"),
        ],
        "filters": [
            ("first_name", "First name", "text"), ("last_name", "Last name", "text"),
            ("functional_record_id", "Vet ID", "text"), ("foundational_id", "National ID", "text"),
            ("license_number", "Licence number", "text"), ("cadre", "Cadre", "text"),
            ("geo_lowest_level_value_id", "Area served", "text"),
        ],
        "deduplicate": [
            {"field_name": "foundational_id", "match_type": "exact", "weight": 0.4},
            {"field_name": "license_number", "match_type": "exact", "weight": 0.2},
            {"field_name": "first_name", "match_type": "fuzzy", "weight": 0.15},
            {"field_name": "last_name", "match_type": "fuzzy", "weight": 0.15},
            {"field_name": "birth_date", "match_type": "exact", "weight": 0.1},
        ],
        "awe_policies": [
            ("15d00000-0000-4000-8000-0000000d0033", "REGISTER", "", "registry.change_request",
             "registry.change_request.veterinarian"),
            ("15d00000-0000-4000-8000-0000000d0034", "INTAKE_FORM", VETERINARIAN_INTAKE, "registry.intake_form",
             "registry.intake_form.veterinarian"),
        ],
    },
]

# Every coded field of the two records, by Master Data list (checked against the pack in CI).
# List column names are translations of the field name, one per registry, but the
# Animal and Veterinarian lists label these fields differently (Animal ID / Vet ID,
# Animal / Name, Area / Area served). Each list shows only its own records, so a
# neutral name reads right on both.
SHARED_COLUMN_LABELS = {"functional_record_id": "ID", "record_name": "Name", "geo_lowest_level_value_id": "Area"}

RECORD_LISTS = {
    "species": "LIVESTOCK_TYPE", "breed": "LIVESTOCK_BREED", "sex": "LIVESTOCK_SEX",
    "acquisition": "LIVESTOCK_ACQUISITION", "gender": "GENDER", "cadre": "LIVESTOCK_VET_CADRE",
    "employer_type": "LIVESTOCK_VET_EMPLOYER",
}

# ======================================================== LivestockEvent activities

_DATE = {"type": "string", "format": "date"}
_ID = {"type": "string", "minLength": 3, "maxLength": 64}
_CONTEXT = {
    "animal_id": {**_ID, "title": "Animal ID"},
    # The owner (or keeper) when the event happened: the Farmer Registry's
    # Farmer ID, with the owner's national ID alongside. A consent for the owner
    # reaches the event through them.
    "farmer_id": {**_ID, "title": "Farmer ID (owner)"},
    "fayda_fan": {**_ID, "title": "Owner's national ID"},
    "geo_lowest_level_value_id": {"type": "string", "title": "Where it happened"},
    "remarks": {"type": "string", "title": "Remarks", "maxLength": 2000},
}
_VET = {
    # Who vaccinated or treated: a Veterinarian record of this registry, or an
    # ID held by another system (a vet registry, a professional council).
    "vet_id": {**_ID, "title": "Vet ID (this registry)"},
    "vet_external_id": {**_ID, "title": "Vet ID (another system)"},
}


def _schema(required: list[str], properties: dict) -> dict:
    return {"type": "object", "required": ["animal_id", "farmer_id"] + required,
            "properties": {**_CONTEXT, **properties}, "additionalProperties": False}


def _attribute(list_code: str, mode: str = "STRICT") -> dict:
    return {"kind": "ATTRIBUTE", "attribute": list_code, "mode": mode}


_REFERENCES = {
    # The animal: a record of this registry's Animal register, by Animal ID, and
    # the activity's subject (the events show on the animal's profile). Entities
    # first: an event never creates an animal, so it must be registered.
    "animal_id": {"kind": "LOCAL_RECORD", "register": "Animal", "match": "functional_record_id",
                  "mode": "STRICT", "subject": True},
    # The Farmer Registry is in another department: the Farmer ID is checked by
    # format only, never looked up.
    "farmer_id": {"kind": "EXTERNAL", "system": "farmer-registry.farmer", "mode": "LENIENT",
                  "pattern": "^[A-Za-z0-9-]{3,64}$", "lookup": False},
    "geo_lowest_level_value_id": {"kind": "GEO", "mode": "LENIENT", "location": True},
}
_VET_REFERENCES = {
    "vet_id": {"kind": "LOCAL_RECORD", "register": "Veterinarian", "match": "functional_record_id",
               "mode": "STRICT"},
    "vet_external_id": {"kind": "EXTERNAL", "system": "vet-registry", "mode": "LENIENT",
                        "pattern": "^[A-Za-z0-9-]{3,64}$", "lookup": False},
}

ACTIVITY_TYPES = [
    {
        "activity_type": "BORN",
        "display_name": "Born",
        "description": "The animal was born. Register the newborn first; this records the birth against it. "
                       "Occurred at: the date of birth.",
        "display_order": 10,
        "payload_schema": _schema([], {
            "dam_id": {**_ID, "title": "Mother (Animal ID)"},
            "birth_weight_kg": {"type": "number", "title": "Birth weight (kg)", "exclusiveMinimum": 0,
                                "maximum": 200},
            "litter_size": {"type": "integer", "title": "Born together (litter size)", "minimum": 1, "maximum": 20},
        }),
        "is_repeatable": False,
        "allow_future_dated": False,
        "reference_rules": {**_REFERENCES, "dam_id": {
            "kind": "LOCAL_RECORD", "register": "Animal", "match": "functional_record_id", "mode": "STRICT"}},
    },
    {
        "activity_type": "VACCINATED",
        "display_name": "Vaccinated",
        "description": "The animal was vaccinated, by a vet or animal health worker. Verified by a supervisor. "
                       "Occurred at: the day of the vaccination.",
        "display_order": 20,
        "payload_schema": _schema(["vaccine"], {
            "vaccine": {"type": "string", "title": "Vaccine"},
            "batch": {"type": "string", "title": "Batch number", "maxLength": 100},
            "dose_number": {"type": "integer", "title": "Dose (1 = first)", "minimum": 1, "maximum": 20},
            "dose_ml": {"type": "number", "title": "Dose (ml)", "exclusiveMinimum": 0, "maximum": 100},
            "next_due_date": {**_DATE, "title": "Next dose due"},
            "campaign": {"type": "string", "title": "Campaign", "maxLength": 300},
            **_VET,
        }),
        "is_repeatable": True,
        # One vaccination per vaccine per day.
        "uniqueness_fields": ["occurred_on", "vaccine"],
        "allow_future_dated": False,
        "requires_verification": True,
        "reference_rules": {**_REFERENCES, **_VET_REFERENCES, "vaccine": _attribute("LIVESTOCK_VACCINE")},
    },
    {
        "activity_type": "TREATED",
        "display_name": "Treated",
        "description": "The animal was treated for a disease or condition. Verified by a supervisor. "
                       "Occurred at: the day of the treatment.",
        "display_order": 30,
        "payload_schema": _schema(["treatment"], {
            "condition": {"type": "string", "title": "Disease or condition"},
            "treatment": {"type": "string", "title": "Treatment"},
            "medicine": {"type": "string", "title": "Medicine", "maxLength": 300},
            "dose": {"type": "string", "title": "Dose", "maxLength": 100},
            "withdrawal_until": {**_DATE, "title": "Milk and meat withdrawal until"},
            **_VET,
        }),
        "is_repeatable": True,
        # One treatment per condition and treatment per day.
        "uniqueness_fields": ["occurred_on", "condition", "treatment"],
        "allow_future_dated": False,
        "requires_verification": True,
        "reference_rules": {**_REFERENCES, **_VET_REFERENCES, "treatment": _attribute("LIVESTOCK_TREATMENT"),
                            "condition": _attribute("LIVESTOCK_DISEASE")},
    },
    {
        "activity_type": "SOLD",
        "display_name": "Sold",
        "description": "The animal was sold. The new owner is set through the Animal register's change request; "
                       "this records the sale. Occurred at: the date of sale.",
        "display_order": 40,
        "payload_schema": _schema(["buyer_type"], {
            "buyer_type": {"type": "string", "title": "Buyer"},
            "buyer_farmer_id": {**_ID, "title": "Buyer's Farmer ID (if a farmer)"},
            "buyer_name": {"type": "string", "title": "Buyer's name", "maxLength": 300},
            "price": {"type": "number", "title": "Price", "minimum": 0},
            "market_name": {"type": "string", "title": "Market", "maxLength": 300},
        }),
        "is_repeatable": True,
        # One sale per day.
        "uniqueness_fields": ["occurred_on"],
        "allow_future_dated": False,
        "reference_rules": {**_REFERENCES, "buyer_type": _attribute("LIVESTOCK_BUYER_TYPE"),
                            "buyer_farmer_id": {"kind": "EXTERNAL", "system": "farmer-registry.farmer",
                                                "mode": "LENIENT", "pattern": "^[A-Za-z0-9-]{3,64}$",
                                                "lookup": False}},
    },
    {
        "activity_type": "DIED",
        "display_name": "Died or slaughtered",
        "description": "The animal died or was slaughtered by the household. No event can follow. "
                       "Occurred at: the day it died.",
        "display_order": 50,
        "payload_schema": _schema(["cause"], {
            "cause": {"type": "string", "title": "Cause"},
            "condition": {"type": "string", "title": "Disease (if known)"},
        }),
        "is_repeatable": False,
        "allow_future_dated": False,
        "reference_rules": {**_REFERENCES, "cause": _attribute("LIVESTOCK_DEATH_CAUSE"),
                            "condition": _attribute("LIVESTOCK_DISEASE", "LENIENT")},
    },
]

INDICATORS = [
    ("ANIMALS_RECORDED", "Animals with events", "animals",
     {"measure": {"fn": "count", "field": "context_id"}, "group_by": []}, 10),
    ("ANIMALS_BY_STATUS", "Animals by status", "animals",
     {"measure": {"fn": "count", "field": "context_id"}, "group_by": ["animal_status"]}, 20),
    ("ANIMALS_VACCINATED", "Animals vaccinated", "animals",
     {"measure": {"fn": "count", "field": "context_id"}, "group_by": [], "filters": {"is_vaccinated": True}}, 30),
    ("ANIMALS_BY_LAST_VACCINE", "Animals by their last vaccine", "animals",
     {"measure": {"fn": "count", "field": "context_id"}, "group_by": ["last_vaccine"],
      "filters": {"is_vaccinated": True}}, 40),
    ("VACCINATIONS", "Vaccinations", "doses",
     {"measure": {"fn": "sum", "field": "vaccination_count"}, "group_by": []}, 50),
    ("TREATMENTS", "Treatments", "treatments",
     {"measure": {"fn": "sum", "field": "treatment_count"}, "group_by": []}, 60),
    ("DEATHS_BY_CAUSE", "Deaths by cause", "animals",
     {"measure": {"fn": "count", "field": "context_id"}, "group_by": ["death_cause"],
      "filters": {"animal_status": "DIED"}}, 70),
]

# Who takes part in each event, by role. Each role reads a payload field and is
# typed by that field's reference rule: the animal (primary) and its mother are
# records of this registry's Animal register, the vet a Veterinarian record or an
# ID held by another system, the farmer and a buying farmer Farmer Registry IDs.
PARTICIPANT_ROLES = {
    "animal": {"field": "animal_id", "primary": True},
    "farmer": {"field": "farmer_id"},
    "dam": {"field": "dam_id"},
    "vet": {"field": "vet_id"},
    "vet_external": {"field": "vet_external_id"},
    "buyer": {"field": "buyer_farmer_id"},
}

# Every coded field of the events, by Master Data list.
ACTIVITY_LISTS = {"vaccine": "LIVESTOCK_VACCINE", "treatment": "LIVESTOCK_TREATMENT",
                  "condition": "LIVESTOCK_DISEASE", "buyer_type": "LIVESTOCK_BUYER_TYPE",
                  "cause": "LIVESTOCK_DEATH_CAUSE"}
