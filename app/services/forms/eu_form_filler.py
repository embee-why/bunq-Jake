"""Fill the official European Accident Statement PDF with values from an
EUAccidentReport. The "template" is the PDF's own AcroForm fields — there is
no template DSL. The mapping below is the entire binding."""

import io
import json
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import BooleanObject, NameObject

from app.models.eu_accident_report import (
    EUAccidentReport,
    EUCircumstance,
    VehicleParty,
)

FORM_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "forms"
    / "European-Accident-Statement.pdf"
)

# Map our enum to the official 1..17 circumstance numbering on the EU form.
# (Box 5 "entering car park / private grounds / track" has no enum equivalent.)
_CIRCUMSTANCE_TO_BOX: dict[EUCircumstance, int] = {
    EUCircumstance.PARKED: 1,
    EUCircumstance.PULLING_OUT_OF_PARKING: 2,
    EUCircumstance.ENTERING_PARKING: 3,
    EUCircumstance.JOINING_MAIN_ROAD: 4,
    EUCircumstance.ENTERING_ROUNDABOUT: 6,
    EUCircumstance.EXITING_ROUNDABOUT: 7,
    EUCircumstance.REAR_END: 8,
    EUCircumstance.SAME_DIRECTION_LANE_CHANGE: 9,
    EUCircumstance.CHANGING_LANES: 10,
    EUCircumstance.OVERTAKING: 11,
    EUCircumstance.TURNING_RIGHT: 12,
    EUCircumstance.TURNING_LEFT: 13,
    EUCircumstance.REVERSING: 14,
    EUCircumstance.ON_OPPOSITE_CARRIAGEWAY: 15,
    EUCircumstance.PRIORITY_ROAD_VIOLATION: 16,
    EUCircumstance.RAN_RED_LIGHT: 17,
}


def _wrap(text: str | None, n_lines: int, line_len: int) -> list[str]:
    """Chop free text into N fixed-width lines for the form's line1/line2/... fields."""
    s = (text or "").strip()
    return [s[i * line_len : (i + 1) * line_len] for i in range(n_lines)]


def _vehicle_text_fields(prefix: str, v: VehicleParty) -> dict[str, str]:
    """prefix is '1-A' or '1-B'. Maps every collected vehicle-party field to its
    PDF AcroForm field name. Empty values are dropped by the caller."""
    insured_addr = _wrap(v.insured_address, 2, 50)
    driver_addr = _wrap(v.driver_address, 2, 50)
    agency_addr = _wrap(v.agency_address, 2, 50)

    motor_make = v.motor_make_type or f"{v.make} {v.model}".strip()

    return {
        # Box 6 — Insured / policyholder
        f"{prefix}6 name insured":              v.insured_name,
        f"{prefix}6 firstname insured":         v.insured_firstname,
        f"{prefix}6 address insured":           insured_addr[0] if insured_addr[0] else v.insured_address,
        f"{prefix}6 postalcode insured":        v.insured_postal_code,
        f"{prefix}6 country insured":           v.insured_country,
        f"{prefix}6 telephone insured":         v.insured_phone,
        # Box 7 — Vehicle (motor + trailer)
        f"{prefix}7 make motor":                motor_make,
        f"{prefix}7 registrationnr motor":      v.registration,
        f"{prefix}7 country registration motor": v.country,
        f"{prefix}7 registrationnr trailer":    v.trailer_registration,
        f"{prefix}7-country registration trailer": v.trailer_country,
        # Box 8 — Insurance
        f"{prefix}8 name insurance":            v.insurer_name,
        f"{prefix}8 policynr insurance":        v.policy_number,
        f"{prefix}8 greencardnr":               v.green_card_number,
        f"{prefix}8-insurance from":            v.insurance_valid_from,
        f"{prefix}8 insurance to":              v.insurance_valid_to,
        f"{prefix}8 name agency":               v.agency_name,
        f"{prefix}8 address agency line1":      agency_addr[0],
        f"{prefix}8 address agency line2":      agency_addr[1],
        f"{prefix}8 country agency":            v.agency_country,
        f"{prefix}8 telephone agency":          v.agency_phone,
        # Box 9 — Driver
        f"{prefix}9 name driver":               v.driver_name,
        f"{prefix}9 firstname driver":          v.driver_firstname,
        f"{prefix}9 dateofbirth":               v.driver_dob,
        f"{prefix}9 address driver line1":      driver_addr[0],
        f"{prefix}9 address driver line2":      driver_addr[1],
        f"{prefix}9 country driver":            v.driver_country,
        f"{prefix}9 telephone driver":          v.driver_phone,
        f"{prefix}9 licencenr driver":          v.driver_license_number,
        f"{prefix}9 category":                  v.driver_license_category,
        f"{prefix}9 valid until":               v.driver_license_valid_until,
    }


def fill_eu_form(report: EUAccidentReport) -> bytes:
    """Return the EU Accident Statement PDF with `report` values filled in.
    Only fields we have data for are written; everything else stays blank."""
    reader = PdfReader(str(FORM_PATH))
    if reader.is_encrypted:
        reader.decrypt("")
    writer = PdfWriter(clone_from=reader)

    loc = _wrap(report.accident_location, 2, 60)
    dmg_a = _wrap(report.damage_vehicle_a, 3, 50)
    dmg_b = _wrap(report.damage_vehicle_b, 3, 50)
    rem = _wrap(report.remarks, 3, 50)

    fields: dict[str, str] = {
        # Section 1 — date / time / place
        "1-1 date":          report.accident_date or "",
        "1-1 time":          report.accident_time or "",
        "1-2 country":       report.accident_country or "",
        "1-2 place line1":   loc[0],
        "1-2 place line2":   loc[1],
        # Section 11 — visible damage
        "1-A11 line1": dmg_a[0], "1-A11 line2": dmg_a[1], "1-A11 line3": dmg_a[2],
        "1-B11 line1": dmg_b[0], "1-B11 line2": dmg_b[1], "1-B11 line3": dmg_b[2],
        # Section 14 — remarks (vehicle A column)
        "1-A14 line1": rem[0], "1-A14 line2": rem[1], "1-A14 line3": rem[2],
    }
    fields.update(_vehicle_text_fields("1-A", report.vehicle_a))
    fields.update(_vehicle_text_fields("1-B", report.vehicle_b))

    # Witness — form has space for one
    if report.witnesses:
        w = report.witnesses[0]
        fields["1 witness line1"] = w.name
        fields["1 witness line2"] = w.address
        fields["1 witness line3"] = w.phone

    # Box 3 — injured persons yes/no
    if report.injured_persons is True:
        fields["1-3 switch1"] = "/yes"
    elif report.injured_persons is False:
        fields["1-3 switch1"] = "/no"

    # Box 4 — material damage to other objects yes/no
    # The form has two switches in box 4 (likely vehicle A vs. anything else);
    # we set both to the same value because the chatbot only collects one boolean.
    if report.material_damage_other_objects is True:
        fields["1-4 switch1"] = "/yes"
        fields["1-4 switch2"] = "/yes"
    elif report.material_damage_other_objects is False:
        fields["1-4 switch1"] = "/no"
        fields["1-4 switch2"] = "/no"

    # Box 12 — circumstance checkboxes (separate per driver)
    for c in report.circumstances:
        idx = _CIRCUMSTANCE_TO_BOX.get(c)
        if idx is not None:
            fields[f"1-A12 {idx}"] = "/On"
    for c in report.circumstances_b:
        idx = _CIRCUMSTANCE_TO_BOX.get(c)
        if idx is not None:
            fields[f"1-B12 {idx}"] = "/On"

    # Tally below box 12 — "state number of boxes marked with a cross"
    n_a = len([c for c in report.circumstances if c in _CIRCUMSTANCE_TO_BOX])
    n_b = len([c for c in report.circumstances_b if c in _CIRCUMSTANCE_TO_BOX])
    if n_a:
        fields["1-A12 inputnr"] = str(n_a)
    if n_b:
        fields["1-B12 inputnr"] = str(n_b)

    fields = {k: v for k, v in fields.items() if v}

    for page in writer.pages:
        try:
            writer.update_page_form_field_values(page, fields, auto_regenerate=False)
        except Exception:
            pass

    if "/AcroForm" in writer._root_object:
        writer._root_object["/AcroForm"].update(
            {NameObject("/NeedAppearances"): BooleanObject(True)}
        )

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def fill_eu_form_from_json(json_path: Path) -> bytes:
    """Load a persisted JSON report and render it to PDF. Used both by the
    finalize-time generator (no — that calls fill_eu_form directly with the in-memory
    Pydantic object) and by the regeneration intent for returning users."""
    data = json.loads(Path(json_path).read_text(encoding="utf-8"))
    return fill_eu_form(EUAccidentReport(**data))
