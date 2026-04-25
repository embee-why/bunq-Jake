from pydantic import BaseModel
from typing import Optional
from enum import Enum


class GPS(BaseModel):
    lat: Optional[float] = None
    lon: Optional[float] = None


class Witness(BaseModel):
    name: str = ""
    address: str = ""
    phone: str = ""


class VehicleParty(BaseModel):
    # Section 6 — Insured / policyholder
    insured_name: str = ""
    insured_firstname: str = ""
    insured_address: str = ""
    insured_postal_code: str = ""
    insured_country: str = ""
    insured_phone: str = ""

    # Section 7 — Vehicle
    motor_make_type: str = ""              # the form's "Make, type"
    make: str = ""                         # legacy / vision-pipeline backfill
    model: str = ""                        # legacy / vision-pipeline backfill
    registration: str = ""
    country: str = ""                      # country of motor registration
    trailer_registration: str = ""
    trailer_country: str = ""

    # Section 8 — Insurance
    insurer_name: str = ""
    policy_number: str = ""
    green_card_number: str = ""
    insurance_valid_from: str = ""         # "YYYY-MM-DD"
    insurance_valid_to: str = ""           # "YYYY-MM-DD"
    agency_name: str = ""
    agency_address: str = ""
    agency_country: str = ""
    agency_phone: str = ""

    # Section 9 — Driver
    driver_name: str = ""
    driver_firstname: str = ""
    driver_dob: str = ""                   # "YYYY-MM-DD"
    driver_address: str = ""
    driver_country: str = ""
    driver_phone: str = ""
    driver_license_number: str = ""
    driver_license_category: str = ""
    driver_license_valid_until: str = ""   # "YYYY-MM-DD"


class EUCircumstance(str, Enum):
    PARKED = "parked"
    PULLING_OUT_OF_PARKING = "pulling_out_of_parking"
    ENTERING_PARKING = "entering_parking"
    EXITING_ROUNDABOUT = "exiting_roundabout"
    ENTERING_ROUNDABOUT = "entering_roundabout"
    REAR_END = "rear_end"
    SAME_DIRECTION_LANE_CHANGE = "same_direction_lane_change"
    OVERTAKING = "overtaking"
    TURNING_RIGHT = "turning_right"
    TURNING_LEFT = "turning_left"
    REVERSING = "reversing"
    ON_OPPOSITE_CARRIAGEWAY = "on_opposite_carriageway"
    CHANGING_LANES = "changing_lanes"
    JOINING_MAIN_ROAD = "joining_main_road"
    PRIORITY_ROAD_VIOLATION = "priority_road_violation"
    RAN_RED_LIGHT = "ran_red_light"


class EUAccidentReport(BaseModel):
    # Section 1 — Accident facts
    accident_date: Optional[str] = None          # "YYYY-MM-DD"
    accident_time: Optional[str] = None          # "HH:MM"
    accident_country: Optional[str] = None
    accident_location: Optional[str] = None      # free-text address
    accident_gps: GPS = GPS()

    # Section 3 / 4 — Persons & property
    injured_persons: Optional[bool] = None
    injured_description: Optional[str] = None
    material_damage_other_objects: Optional[bool] = None  # Box 4

    # Section 5 — Witnesses
    witnesses: list[Witness] = []

    # Sections 6-9 — Vehicles
    vehicle_a: VehicleParty = VehicleParty()
    vehicle_b: VehicleParty = VehicleParty()

    # Section 12 — 17-point circumstances checklist (separate per driver)
    circumstances: list[EUCircumstance] = []        # vehicle A
    circumstances_b: list[EUCircumstance] = []      # vehicle B

    # Section 11 — Visible damage (auto-filled by vision pipeline)
    damage_vehicle_a: Optional[str] = None
    damage_vehicle_b: Optional[str] = None

    # Section 13 / 14 — Sketch and remarks
    sketch_description: Optional[str] = None
    remarks: Optional[str] = None

    # Links
    linked_claim_id: Optional[str] = None
    s3_attachment_key: Optional[str] = None
