from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
import uuid

class GpsCoordinates(BaseModel):
    lat: Optional[float] = None
    lon: Optional[float] = None

class ExifFlags(BaseModel):
    gps_missing: bool = True
    software_edit_detected: bool = False
    timestamp_missing: bool = True

class TruthMetadata(BaseModel):
    capture_timestamp_utc: Optional[str] = None
    gps_coordinates: GpsCoordinates = GpsCoordinates()
    camera_make: str = ""
    camera_model: str = ""
    software_edited: str = ""
    has_gps: bool = False
    flags: ExifFlags = ExifFlags()

class DamageRegion(BaseModel):
    location: str
    damage_type: str
    area_percentage: float

class CostEstimate(BaseModel):
    min: float
    max: float
    basis: str = "EU repair market Q1-2026"

class FraudSignals(BaseModel):
    recommendation: str = "PASS"
    ai_generated_probability: float = 0.0
    weather_damage_mismatch: bool = False
    stock_photo_indicators: list[str] = []
    stock_photo_risk_score: int = 0
    ai_generated_risk: str = "LOW"

class AiAssessment(BaseModel):
    model_used: str
    object_type: str = ""
    object_details: dict = {}
    damage_regions: list[DamageRegion] = []
    severity_score: int = 0
    severity_criteria_applied: list[str] = []
    estimated_repair_cost_eur: CostEstimate = CostEstimate(min=0, max=0)
    explainability_statement: str = ""
    total_loss_flag: bool = False
    confidence: float = 0.0
    uncertainty_flags: list[str] = []
    fraud_signals: FraudSignals = FraudSignals()

class StorageRefs(BaseModel):
    attachment_ids: list[str] = []
    draft_payment_id: Optional[str] = None

class GdprBlock(BaseModel):
    data_subject_consent_ref: str
    processing_purpose: str = "insurance_claim_assessment"
    retention_days: int = 1825  # 5 years
    lawful_basis: str = "contract_performance"

class Claim(BaseModel):
    claim_id: str = Field(default_factory=lambda: f"clm_{uuid.uuid4()}")
    schema_version: str = "1.0.0"
    created_at_utc: str = Field(default_factory=lambda: datetime.utcnow().isoformat() + "Z")
    gdpr: GdprBlock
    storage: StorageRefs = StorageRefs()
    truth_metadata: TruthMetadata = TruthMetadata()
    ai_assessment: AiAssessment
    workflow_state: str = "created"
    hitl_required: bool = False
    hitl_trigger_reason: Optional[str] = None
    explainability: dict = {}
    weather_context: dict = {}
    fraud_detail: dict = {}
