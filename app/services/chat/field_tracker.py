"""Group the ~50 EU Accident Statement fields into themed sections so the
chatbot can ask for several related fields in one turn instead of one-at-a-time.

Each Section has a single warm intro that elicits everything in `field_paths`.
The agent advances when all `minimum` paths are filled OR the user says skip.
"""
from dataclasses import dataclass, field

from app.models.eu_accident_report import EUAccidentReport


@dataclass(frozen=True)
class Section:
    key: str
    intro: str
    field_paths: tuple[str, ...]
    minimum: tuple[str, ...]


SECTIONS: list[Section] = [
    Section(
        key="accident_facts",
        intro="When and where did the accident happen?\n\nDate, time, country, and address please.",
        field_paths=(
            "accident_date", "accident_time", "accident_country", "accident_location",
        ),
        minimum=("accident_date", "accident_time", "accident_location"),
    ),
    Section(
        key="people_status",
        intro="Was anyone injured?\n\nWas anything else damaged besides the two cars?",
        field_paths=(
            "injured_persons", "injured_description", "material_damage_other_objects",
        ),
        minimum=("injured_persons",),
    ),
    Section(
        key="vehicle_a_basics",
        intro="Your vehicle plate, country, and make or model please.",
        field_paths=(
            "vehicle_a.registration", "vehicle_a.country", "vehicle_a.motor_make_type",
            "vehicle_a.trailer_registration", "vehicle_a.trailer_country",
        ),
        minimum=("vehicle_a.registration", "vehicle_a.motor_make_type"),
    ),
    Section(
        key="vehicle_a_insurance",
        intro="Your insurance details please.\n\nInsurer, policy number, valid-from and valid-to dates, and agency if any please.",
        field_paths=(
            "vehicle_a.insurer_name", "vehicle_a.policy_number", "vehicle_a.green_card_number",
            "vehicle_a.insurance_valid_from", "vehicle_a.insurance_valid_to",
            "vehicle_a.agency_name", "vehicle_a.agency_address",
            "vehicle_a.agency_country", "vehicle_a.agency_phone",
        ),
        minimum=("vehicle_a.insurer_name", "vehicle_a.policy_number"),
    ),
    Section(
        key="vehicle_a_insured",
        intro="Policyholder for your car please.\n\nName, address, postal code, and phone please. Say 'me' if it's you.",
        field_paths=(
            "vehicle_a.insured_name", "vehicle_a.insured_firstname",
            "vehicle_a.insured_address", "vehicle_a.insured_postal_code",
            "vehicle_a.insured_country", "vehicle_a.insured_phone",
        ),
        minimum=("vehicle_a.insured_name",),
    ),
    Section(
        key="vehicle_a_driver",
        intro="Tell me about you as the driver.\n\nName, date of birth, address, phone, and licence number with category and expiry please.",
        field_paths=(
            "vehicle_a.driver_name", "vehicle_a.driver_firstname", "vehicle_a.driver_dob",
            "vehicle_a.driver_address", "vehicle_a.driver_country", "vehicle_a.driver_phone",
            "vehicle_a.driver_license_number", "vehicle_a.driver_license_category",
            "vehicle_a.driver_license_valid_until",
        ),
        minimum=(
            "vehicle_a.driver_name", "vehicle_a.driver_firstname",
            "vehicle_a.driver_license_number",
        ),
    ),
    Section(
        key="vehicle_b_basics",
        intro="The other vehicle's plate, country, and make or model please.",
        field_paths=(
            "vehicle_b.registration", "vehicle_b.country", "vehicle_b.motor_make_type",
            "vehicle_b.trailer_registration", "vehicle_b.trailer_country",
        ),
        minimum=("vehicle_b.registration",),
    ),
    Section(
        key="vehicle_b_insurance",
        intro="The other party's insurance details please.\n\nInsurer, policy number, and valid dates please.",
        field_paths=(
            "vehicle_b.insurer_name", "vehicle_b.policy_number", "vehicle_b.green_card_number",
            "vehicle_b.insurance_valid_from", "vehicle_b.insurance_valid_to",
            "vehicle_b.agency_name", "vehicle_b.agency_address",
            "vehicle_b.agency_country", "vehicle_b.agency_phone",
        ),
        minimum=("vehicle_b.insurer_name",),
    ),
    Section(
        key="vehicle_b_insured",
        intro="The other vehicle's policyholder please.\n\nName, address, postal code, and phone please.",
        field_paths=(
            "vehicle_b.insured_name", "vehicle_b.insured_firstname",
            "vehicle_b.insured_address", "vehicle_b.insured_postal_code",
            "vehicle_b.insured_country", "vehicle_b.insured_phone",
        ),
        minimum=("vehicle_b.insured_name",),
    ),
    Section(
        key="vehicle_b_driver",
        intro="Tell me about the other driver.\n\nName, date of birth, phone, and licence number with category and expiry please.",
        field_paths=(
            "vehicle_b.driver_name", "vehicle_b.driver_firstname", "vehicle_b.driver_dob",
            "vehicle_b.driver_address", "vehicle_b.driver_country", "vehicle_b.driver_phone",
            "vehicle_b.driver_license_number", "vehicle_b.driver_license_category",
            "vehicle_b.driver_license_valid_until",
        ),
        minimum=("vehicle_b.driver_name",),
    ),
    Section(
        key="circumstances_a",
        intro=(
            "What were YOU doing at the moment of impact?\n\nPick any that apply please:\n\n"
            "parked, pulling_out_of_parking, entering_parking, exiting_roundabout, "
            "entering_roundabout, rear_end, same_direction_lane_change, overtaking, "
            "turning_right, turning_left, reversing, on_opposite_carriageway, "
            "changing_lanes, joining_main_road, priority_road_violation, ran_red_light."
        ),
        field_paths=("circumstances",),
        minimum=("circumstances",),
    ),
    Section(
        key="circumstances_b",
        intro="And the other driver — same list please.",
        field_paths=("circumstances_b",),
        minimum=("circumstances_b",),
    ),
    Section(
        key="witnesses",
        intro="Were there any witnesses?\n\nIf yes, name, address, and phone please. If not, just say 'no'.",
        field_paths=("witnesses",),
        minimum=(),
    ),
    Section(
        key="remarks",
        intro="Anything else to add?\n\nOr say 'no remarks'.",
        field_paths=("remarks",),
        minimum=(),
    ),
]

SKIP_PHRASES = (
    "skip", "next", "don't have", "do not have", "dont have",
    "don't know", "do not know", "dont know",
    "no idea", "not sure", "n/a", "na",
    "no witnesses", "no remarks", "none", "nothing",
    "move on", "go on", "continue",
)


def _get_nested(obj: object, path: str):
    for part in path.split("."):
        if not hasattr(obj, part):
            return None
        obj = getattr(obj, part)
    return obj


def _is_missing(value) -> bool:
    if isinstance(value, bool):
        return False
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    if isinstance(value, list) and len(value) == 0:
        return True
    return False


def section_filled(report: EUAccidentReport, section: Section) -> bool:
    """A section is filled when every path in `minimum` has a value."""
    return all(not _is_missing(_get_nested(report, p)) for p in section.minimum)


def filled_paths(report: EUAccidentReport, section: Section) -> list[str]:
    return [p for p in section.field_paths if not _is_missing(_get_nested(report, p))]


def missing_paths(report: EUAccidentReport, section: Section) -> list[str]:
    return [p for p in section.field_paths if _is_missing(_get_nested(report, p))]


def current_section(
    report: EUAccidentReport, skipped: set[str] = frozenset()
) -> Section | None:
    """First section whose minimum isn't satisfied AND hasn't been explicitly skipped."""
    for s in SECTIONS:
        if s.key in skipped:
            continue
        if not section_filled(report, s):
            return s
    return None


# --- Backwards-compatible API used elsewhere -------------------------------

def compute_missing(report: EUAccidentReport) -> list[str]:
    """Return remaining field paths across all sections (flat list, priority order)."""
    out: list[str] = []
    for s in SECTIONS:
        for p in s.minimum:
            if _is_missing(_get_nested(report, p)):
                out.append(p)
    return out


def next_question(report: EUAccidentReport) -> tuple[str, str] | None:
    s = current_section(report)
    if s is None:
        return None
    return (s.key, s.intro)


def is_skip_phrase(text: str | None) -> bool:
    if not text:
        return False
    t = text.strip().lower()
    return any(t == p or t.startswith(p + " ") or t.startswith(p + ".") for p in SKIP_PHRASES)
