-- BigQuery SQL DDL and Sample Data Setup
-- For Clinical Prior Authorization (ePA) & E-Prescription System

-- Create Dataset (uncomment and replace project_id if running on live BigQuery)
-- CREATE SCHEMA IF NOT EXISTS `clinical_ops_dataset`;

-- 1. Create Formulary Guidelines Table
CREATE TABLE IF NOT EXISTS `clinical_ops_dataset.formulary_rules` (
  medication STRING OPTIONS(description="Name of the drug, e.g., Ozempic"),
  tier STRING OPTIONS(description="Formulary tier: Preferred, Non-Preferred, etc."),
  requires_pa BOOLEAN OPTIONS(description="True if Electronic Prior Authorization is required"),
  step_therapy_rules STRING OPTIONS(description="Required steps or alternatives before authorization"),
  preferred_alternatives ARRAY<STRING> OPTIONS(description="Approved alternative drugs in lower tiers")
);

-- 2. Create Prior Authorization History Table
CREATE TABLE IF NOT EXISTS `clinical_ops_dataset.prior_auth_history` (
  auth_id STRING OPTIONS(description="Prior Authorization ID, e.g., AUTH-12345"),
  patient_id STRING OPTIONS(description="Unique patient identifier, e.g., PAT-99221"),
  medication STRING OPTIONS(description="Medication name"),
  status STRING OPTIONS(description="Status of previous request: Approved, Denied, Expired"),
  denial_reason STRING OPTIONS(description="Reason if the PA was denied"),
  last_updated_date DATE OPTIONS(description="Date of the last record update")
);

-- 3. Populate Sample Formulary Rules
INSERT INTO `clinical_ops_dataset.formulary_rules` (medication, tier, requires_pa, step_therapy_rules, preferred_alternatives)
VALUES 
  ('Ozempic', 'Tier 3 (Non-Preferred Brand)', TRUE, 'Patient must try Metformin or lifestyle modifications for at least 6 months.', ['Metformin', 'Glipizide']),
  ('Wegovy', 'Tier 4 (Specialty)', TRUE, 'Patient must document BMI >= 30 and participate in a weight management program.', ['Phentermine']),
  ('Metformin', 'Tier 1 (Preferred Generic)', FALSE, 'No restrictions. Approved for immediate standard delivery.', []);

-- 4. Populate Sample Prior Authorization History
INSERT INTO `clinical_ops_dataset.prior_auth_history` (auth_id, patient_id, medication, status, denial_reason, last_updated_date)
VALUES
  ('PA-99221-OLD', 'PAT-99221', 'Ozempic', 'Denied', 'No documented trial of step-therapy alternative (Metformin).', DATE('2025-06-18')),
  ('PA-44112-OLD', 'PAT-44112', 'Ozempic', 'Expired', 'Authorization window expired.', DATE('2024-12-10')),
  ('PA-55555-ACT', 'PAT-55555', 'Wegovy', 'Approved', NULL, DATE('2026-01-15'));
