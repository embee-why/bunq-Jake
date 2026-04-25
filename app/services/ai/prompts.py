import json

SYSTEM_PROMPT = """You are a certified damage assessment AI operating under EU AI Act Article 6 \
high-risk classification. Your outputs feed directly into regulated insurance workflows. \
Rules:
- Examine the ENTIRE image before focusing on damage areas.
- Be precise and conservative — never guess; flag uncertainty explicitly.
- ALWAYS return valid JSON only — no prose, no markdown fences outside the JSON object.
- If a field cannot be determined from the image, use null — never fabricate values."""

PASS1_PROMPT = """Analyze this image thoroughly and return ONLY valid JSON with no markdown fences.

Identify the damaged object, all visible damage regions, and assess image quality.
For vehicles: look for registration plates, badges, and body panel labels to identify make/model.
List EVERY distinct damage region you can see — do not merge separate damage areas into one.

Return this exact structure:
{
  "object_type": "car",
  "object_details": {
    "make": "string or null",
    "model": "string or null",
    "approximate_year": "string or null",
    "color": "string or null",
    "visible_plate": "string or null"
  },
  "damage_regions": [
    {
      "location": "specific panel or part name (e.g. front-left bumper, windscreen, rear quarter panel)",
      "damage_type": "one of: dent | scratch | shatter | crack | flood | fire | deformation | paint | none",
      "severity_hint": "one of: minor | moderate | severe",
      "area_percentage": 0.0
    }
  ],
  "image_quality": {
    "resolution": "high | medium | low",
    "lighting": "adequate | poor | overexposed",
    "angle_coverage": "single | multiple",
    "obstructions": "list of anything blocking the view, or empty list"
  },
  "scene_context": "brief description of surroundings (road, parking lot, garage, etc.)",
  "confidence": 0.0
}"""

SEVERITY_RUBRIC = """
SEVERITY SCALE — cite EVERY criterion that applies, not just one:
1-2: Cosmetic only. Single surface mark, no structural or functional impact whatsoever.
3-4: Minor. Multiple cosmetic marks OR one functional component affected (e.g. sensor housing, trim clip).
5-6: Moderate. One structural panel deformed OR one safety-adjacent system affected (e.g. headlight, bumper beam).
7-8: Severe. Multiple structural panels OR frame/airbag/crumple zone involvement OR flood/fire damage to interior.
9-10: Total loss. Frame bent beyond repair, safety systems fully triggered, or vehicle unsafe to operate.

COST GUIDANCE (EU market, 2026):
- Cosmetic scratch/paint: €200–€800
- Single dent (PDR eligible): €300–€900
- Panel replacement: €600–€2000
- Bumper assembly: €800–€2500
- Airbag + restraints: €2000–€5000
- Structural frame repair: €3000–€8000+
- Total loss threshold: typically >70% of vehicle market value"""


def pass2_prompt(pass1_result: dict) -> str:
    return f"""Object and damage identified in Pass 1:
{json.dumps(pass1_result, indent=2)}

{SEVERITY_RUBRIC}

Consider ALL damage regions listed above — the severity score must reflect the WORST combination present.
Also account for likely hidden damage behind visible deformation (e.g. a bent bumper often means damaged beam underneath).

Return ONLY valid JSON:
{{
  "severity_score": 0,
  "severity_criteria_applied": ["list every rubric criterion that matched"],
  "hidden_damage_likely": false,
  "estimated_repair_cost_eur": {{"min": 0, "max": 0, "basis": "EU repair market 2026"}},
  "total_loss_flag": false,
  "explainability_statement": "Severity X/10 was assigned because [specific damage] meets criteria [Y and Z]. The cost estimate of €A–€B is based on [specific repair type] at EU market rates.",
  "confidence": 0.0,
  "uncertainty_flags": ["list reasons confidence is below 1.0, e.g. single_angle, poor_lighting, partial_view"]
}}"""


def pass3_prompt(weather_context: dict) -> str:
    return f"""Weather recorded at the GPS location and timestamp from the image EXIF:
{json.dumps(weather_context, indent=2)}

Examine the image carefully for ALL of the following fraud signals:

STOCK PHOTO signals: unusually perfect studio lighting, watermark traces, absence of realistic background, \
image appears professionally staged.
STAGING signals: damage is isolated with no surrounding debris, vehicle is suspiciously clean elsewhere, \
background does not match claimed incident type.
AI-GENERATED signals: impossibly perfect textures, non-Euclidean reflections, uniform grain, \
lack of chromatic aberration typical of real cameras.
WEATHER MISMATCH: damage type (hail dents, flood water marks, ice cracks) inconsistent with \
the actual weather conditions recorded above.

Return ONLY valid JSON:
{{
  "stock_photo_indicators": ["list specific visual tells, or empty list"],
  "staging_indicators": ["list specific staging tells, or empty list"],
  "ai_generated_indicators": ["list specific AI-generation tells, or empty list"],
  "weather_damage_mismatch": false,
  "weather_mismatch_explanation": "string or null",
  "ai_generated_probability": 0.0,
  "recommendation": "PASS | REVIEW | REJECT",
  "rejection_reasons": ["list reasons if REJECT, else empty list"]
}}"""
