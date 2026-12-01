"""Hand-authored equipment catalog for the fictional company.

Everything here is invented for a demo/POC. Manufacturer names, model numbers,
part numbers and fault codes are fictional. Technical guidance is generic,
industry-typical practice and must not be used on real equipment.
"""

COMPANY = {
    "company_id": "NFS",
    "name": "Northwind Field Services",
    "tagline": "Keeping industrial sites running, 24/7.",
    "hq": {"city": "Columbus", "state": "OH", "country": "US"},
    "founded": 2009,
    "employees": 340,
    "service_lines": [
        "Rotating equipment",
        "HVAC & refrigeration",
        "Power generation",
        "Material handling",
        "Steam & boilers",
        "Drives & controls",
    ],
    "service_platform": "NorthwindOps (fictional CMMS / work-order system)",
    "dispatch_phone": "+1-555-0100",
    "disclaimer": "Fictional company created for a demo. All data is synthetic.",
}

# Fictional OEMs. Short code is used in part numbers.
MANUFACTURERS = {
    "AQF": {"name": "AquaForce Pumps", "country": "US"},
    "CMP": {"name": "Compressa Air Systems", "country": "DE"},
    "CLM": {"name": "ClimaTek", "country": "US"},
    "VLT": {"name": "Voltrion Power", "country": "US"},
    "FRS": {"name": "FrostLine Chillers", "country": "JP"},
    "LFT": {"name": "LiftMate Equipment", "country": "SE"},
    "STM": {"name": "SteamCore Boilers", "country": "US"},
    "CVY": {"name": "ConveyRight", "country": "US"},
    "DRV": {"name": "DriveLogic", "country": "FI"},
    "MTR": {"name": "Magnatorque Motors", "country": "BR"},
}

# Visible / reportable issue categories a technician (or the vision model) can tag.
ISSUE_CATEGORIES = [
    {"id": "LEAK_FLUID", "name": "Fluid leak", "description": "Water, oil, coolant, fuel or refrigerant visibly leaking or pooling.", "visual_cues": ["puddle under unit", "wet residue", "oil sheen", "drips at seal/flange"], "default_priority": "P2"},
    {"id": "CORROSION", "name": "Corrosion / rust", "description": "Surface rust, pitting or scale on housings, pipes, fins or terminals.", "visual_cues": ["orange/brown staining", "flaking metal", "white/green terminal deposits"], "default_priority": "P3"},
    {"id": "OVERHEAT", "name": "Overheating", "description": "Component running hot; discoloration, burnt smell, high-temp alarm.", "visual_cues": ["discolored paint", "melted insulation", "scorch marks", "thermal camera hotspot"], "default_priority": "P2"},
    {"id": "ABNORMAL_NOISE", "name": "Abnormal noise / vibration", "description": "Grinding, knocking, squealing, cavitation or excessive vibration.", "visual_cues": ["loose mounting bolts", "worn coupling", "cracked base"], "default_priority": "P2"},
    {"id": "BELT_WEAR", "name": "Belt / chain wear", "description": "Frayed, cracked, glazed, misaligned or slipping belts and chains.", "visual_cues": ["frayed edges", "cracks across belt", "belt tracking off pulley", "black dust"], "default_priority": "P3"},
    {"id": "ELECTRICAL_DAMAGE", "name": "Electrical damage", "description": "Burnt wiring, arcing, tripped breakers, damaged insulation.", "visual_cues": ["blackened terminals", "melted wire jacket", "arc marks"], "default_priority": "P1"},
    {"id": "FAULT_CODE", "name": "Controller fault / alarm", "description": "Fault or alarm code shown on HMI, controller display or indicator LEDs.", "visual_cues": ["code on LCD", "red alarm LED", "flashing status light"], "default_priority": "P2"},
    {"id": "PHYSICAL_DAMAGE", "name": "Physical / impact damage", "description": "Dents, cracks, broken guards, bent frames from impact.", "visual_cues": ["dented panel", "missing guard", "cracked housing"], "default_priority": "P3"},
    {"id": "OPERATIONAL", "name": "Operating / control problem", "description": "Unit runs but behaves wrong: short-cycling, won't start or load, hunting, low output, setpoint not held.", "visual_cues": ["rapid start/stop", "gauge hunting", "controller alarm history"], "default_priority": "P3"},
    {"id": "FOULING", "name": "Fouling / blockage", "description": "Dirty filters, clogged coils, scale build-up, debris obstruction.", "visual_cues": ["dirty filter media", "matted coil fins", "debris in intake", "scale deposits"], "default_priority": "P3"},
    {"id": "SAFETY_HAZARD", "name": "Immediate safety hazard", "description": "Condition that poses risk to people: exposed live parts, gas/fuel smell, fire, missing guarding on moving parts.", "visual_cues": ["smoke", "open live panel", "missing guard on rotating part"], "default_priority": "P1"},
]

PRIORITIES = {
    "P1": {"name": "Emergency", "response_hours": 4},
    "P2": {"name": "Urgent", "response_hours": 24},
    "P3": {"name": "Routine", "response_hours": 72},
    "P4": {"name": "Planned", "response_hours": 336},
}

GENERIC_SAFETY = [
    "Apply lockout/tagout (LOTO) to all energy sources before opening guards or panels; verify zero energy with a test.",
    "Wear required PPE: safety glasses, gloves, hearing protection and safety footwear as a minimum.",
    "Do not bypass interlocks, guards or safety devices.",
    "Stop and escalate to a supervisor if you detect smoke, fuel or gas odour, or exposed live conductors.",
]

# ---------------------------------------------------------------------------
# Equipment models. Each one becomes: a catalog entry, a maintenance manual,
# a set of installed assets and a history of work orders.
# ---------------------------------------------------------------------------
MODELS = [
    {
        "model_id": "AQF-CP200",
        "type": "centrifugal_pump",
        "type_name": "Centrifugal Pump",
        "category": "Rotating equipment",
        "mfr": "AQF",
        "model_name": "AquaForce CP-200 End-Suction Pump",
        "image_queries": ["centrifugal pump", "industrial water pump", "end suction pump"],
        "specs": {"flow_gpm": 450, "head_ft": 160, "motor_hp": 30, "speed_rpm": 3550, "seal": "single mechanical seal", "casing": "ductile iron", "max_temp_f": 225},
        "pm_tasks": [
            ("Weekly", "Inspect mechanical seal area for leakage; small weep (<5 drops/min) acceptable."),
            ("Monthly", "Check bearing temperature (should be < 180°F) and vibration (< 0.3 in/s RMS)."),
            ("Quarterly", "Grease motor and pump bearings with 2 shots NLGI #2 lithium-complex grease; do not over-grease."),
            ("Annually", "Check coupling alignment (< 0.002 in offset), inspect impeller wear ring clearance."),
        ],
        "fault_codes": [],
        "symptoms": [
            ("Seal leaking steadily", "LEAK_FLUID", ["Worn mechanical seal faces", "Dry running damaged seal", "Shaft misalignment"], "Isolate pump, drain casing, replace mechanical seal kit AQF-SK-200. Check alignment before restart."),
            ("Rattling / gravel-like noise at suction", "ABNORMAL_NOISE", ["Cavitation from low suction pressure", "Clogged suction strainer", "Partially closed suction valve"], "Verify suction valve fully open, clean strainer, confirm NPSH available exceeds 12 ft."),
            ("Bearing housing hot to the touch", "OVERHEAT", ["Over-greasing", "Bearing failure", "Misalignment"], "Measure temperature; if > 200°F shut down. Replace bearings AQF-BRG-6309 and re-align coupling."),
            ("Low flow / pressure", "FOULING", ["Worn impeller", "Air entrainment", "Wrong rotation after motor work"], "Bump-test rotation, check for air leaks on suction, inspect impeller."),
        ],
        "parts": [("AQF-SK-200", "Mechanical seal kit, CP-200", 285.00), ("AQF-BRG-6309", "Bearing 6309-2Z (pair)", 96.00), ("AQF-IMP-200-9", "Impeller 9 in, bronze", 940.00), ("AQF-CPL-30", "Jaw coupling insert", 42.00)],
    },
    {
        "model_id": "CMP-RS75",
        "type": "air_compressor",
        "type_name": "Rotary Screw Air Compressor",
        "category": "Rotating equipment",
        "mfr": "CMP",
        "model_name": "Compressa RS-75 Rotary Screw Compressor",
        "image_queries": ["rotary screw compressor", "industrial air compressor"],
        "specs": {"motor_hp": 75, "capacity_cfm": 320, "max_pressure_psi": 125, "cooling": "air-cooled", "oil": "synthetic PAO", "controller": "AirSmart 3"},
        "pm_tasks": [
            ("Daily", "Drain condensate from receiver and check oil level in sight glass."),
            ("Every 2,000 h", "Replace air filter CMP-AF-75 and inspect separator differential pressure."),
            ("Every 4,000 h", "Replace oil filter CMP-OF-75 and oil (8 gal synthetic)."),
            ("Every 8,000 h", "Replace oil separator element CMP-SEP-75."),
        ],
        "fault_codes": [
            ("E01", "High discharge temperature (> 230°F)", ["Low oil level", "Blocked cooler", "Failed thermal valve"], "Check oil level, clean cooler fins, test thermal valve."),
            ("E04", "Motor overload trip", ["Low supply voltage", "Seized airend", "Loose terminals"], "Measure voltage on all 3 phases, check terminals, rotate airend by hand (LOTO)."),
            ("E07", "Separator differential pressure high (> 15 psi)", ["Clogged separator element"], "Replace separator element CMP-SEP-75."),
            ("W12", "Service interval due", ["Run-hour counter reached maintenance interval"], "Perform scheduled service and reset counter from Service menu."),
        ],
        "symptoms": [
            ("Oil carry-over into air lines", "LEAK_FLUID", ["Failed separator", "Overfilled oil", "Blocked scavenge line"], "Check oil level, clean scavenge orifice, replace separator."),
            ("Compressor short-cycling", "OPERATIONAL", ["Undersized receiver", "Pressure band too narrow", "Air leaks"], "Widen load/unload band to 10 psi, perform leak survey."),
        ],
        "parts": [("CMP-AF-75", "Air filter element", 68.00), ("CMP-OF-75", "Oil filter", 54.00), ("CMP-SEP-75", "Oil separator element", 310.00), ("CMP-OIL-8G", "Synthetic compressor oil, 8 gal", 420.00)],
    },
    {
        "model_id": "CLM-RTU15",
        "type": "rooftop_hvac",
        "type_name": "Rooftop HVAC Unit",
        "category": "HVAC & refrigeration",
        "mfr": "CLM",
        "model_name": "ClimaTek RTU-15 Packaged Rooftop Unit",
        "image_queries": ["rooftop air conditioning unit", "rooftop HVAC unit"],
        "specs": {"cooling_tons": 15, "heating": "natural gas 250 MBH", "refrigerant": "R-454B", "voltage": "460V/3ph", "economizer": True, "controller": "ClimaLink"},
        "pm_tasks": [
            ("Monthly", "Replace or inspect filters (4 x 20x25x2 MERV 8)."),
            ("Quarterly", "Inspect belts, clean condensate drain and trap, check economizer damper operation."),
            ("Semi-annually", "Clean condenser coil with low-pressure water from inside out; check refrigerant pressures and superheat."),
            ("Annually", "Inspect heat exchanger for cracks, test flame sensor, verify CO in flue < 100 ppm."),
        ],
        "fault_codes": [
            ("HP1", "High refrigerant pressure lockout", ["Dirty condenser coil", "Failed condenser fan motor", "Overcharge"], "Clean coil, verify all condenser fans run, check charge."),
            ("LP1", "Low refrigerant pressure lockout", ["Refrigerant leak", "Frozen evaporator", "Dirty filters"], "Check filters and airflow; leak-check with electronic detector. Refrigerant work requires certified tech."),
            ("IGN3", "Ignition failure, 3 attempts", ["Dirty flame sensor", "Gas valve closed", "Faulty igniter"], "Verify gas supply, clean flame sensor with fine emery cloth, test igniter resistance."),
        ],
        "symptoms": [
            ("Water dripping from unit / ceiling below", "LEAK_FLUID", ["Clogged condensate drain", "Cracked drain pan"], "Clear drain line and trap, inspect drain pan."),
            ("Condenser coil matted with debris", "FOULING", ["Cottonwood / debris accumulation"], "Clean coil inside-out with coil cleaner and low pressure water."),
            ("Belt squealing on startup", "BELT_WEAR", ["Loose or glazed blower belt"], "Replace belt CLM-BLT-A48 and set tension to 1/2 in deflection."),
        ],
        "parts": [("CLM-FLT-2025", "Filter 20x25x2 MERV 8 (case of 12)", 78.00), ("CLM-BLT-A48", "Blower belt A48", 18.50), ("CLM-FS-01", "Flame sensor", 36.00), ("CLM-CFM-1HP", "Condenser fan motor 1 HP", 365.00)],
    },
    {
        "model_id": "VLT-DG500",
        "type": "diesel_generator",
        "type_name": "Diesel Standby Generator",
        "category": "Power generation",
        "mfr": "VLT",
        "model_name": "Voltrion DG-500 Diesel Standby Generator",
        "image_queries": ["diesel generator", "standby generator industrial"],
        "specs": {"rating_kw": 500, "voltage": "480V/3ph", "fuel": "ULSD diesel", "tank_gal": 1200, "transfer_switch": "ATS 800A", "controller": "PowerSense 7"},
        "pm_tasks": [
            ("Weekly", "Exercise generator under no load for 30 min; check for leaks and alarms."),
            ("Monthly", "Check coolant level, battery voltage (> 12.6 V rested), block heater operation."),
            ("Annually", "Change oil and filters, fuel filters, test coolant freeze point, load bank test at 75% for 2 h."),
        ],
        "fault_codes": [
            ("SD-21", "Low oil pressure shutdown", ["Low oil level", "Failed oil pressure sender", "Oil pump wear"], "Check oil level; verify with mechanical gauge before replacing sender."),
            ("SD-34", "High coolant temperature shutdown", ["Low coolant", "Radiator blocked", "Failed thermostat"], "Allow to cool before opening cap. Check level, clean radiator."),
            ("W-08", "Low battery voltage", ["Failed charger", "Aged batteries"], "Check charger output (13.5–14.2 V), load-test batteries."),
            ("FTS", "Fail to start", ["Fuel starvation", "Air in fuel system", "Weak batteries"], "Check fuel level, bleed fuel system, test batteries."),
        ],
        "symptoms": [
            ("Fuel or oil leaking under skid", "LEAK_FLUID", ["Loose fitting", "Failed gasket"], "Contain spill with absorbent, identify source, tighten/replace. Report environmental release per site policy."),
            ("Black smoke under load", "OVERHEAT", ["Clogged air filter", "Injector issue", "Overload"], "Check air filter restriction indicator, verify load < rating."),
            ("Wet stacking (oily exhaust residue)", "FOULING", ["Prolonged light-load running"], "Schedule load bank test at 75% load."),
        ],
        "parts": [("VLT-OF-500", "Oil filter", 48.00), ("VLT-FF-500", "Fuel filter set", 112.00), ("VLT-AF-500", "Air filter element", 165.00), ("VLT-BAT-31", "Battery Group 31 AGM", 240.00)],
    },
    {
        "model_id": "FRS-AC200",
        "type": "air_cooled_chiller",
        "type_name": "Air-Cooled Chiller",
        "category": "HVAC & refrigeration",
        "mfr": "FRS",
        "model_name": "FrostLine AC-200 Air-Cooled Scroll Chiller",
        "image_queries": ["air cooled chiller", "industrial chiller"],
        "specs": {"capacity_tons": 200, "compressors": "4 x scroll, 2 circuits", "refrigerant": "R-32", "leaving_water_f": 44, "voltage": "460V/3ph", "controller": "FrostView"},
        "pm_tasks": [
            ("Monthly", "Log suction/discharge pressures, superheat, subcooling and approach temperatures."),
            ("Quarterly", "Inspect condenser fans and coils; check flow switch operation."),
            ("Annually", "Test oil acidity, clean strainer, inspect electrical connections with thermal camera."),
        ],
        "fault_codes": [
            ("A101", "Low evaporator water flow", ["Pump off", "Clogged strainer", "Failed flow switch"], "Verify chilled water pump runs, clean strainer, test flow switch."),
            ("A205", "Circuit 2 high discharge pressure", ["Dirty coil", "Fan failure"], "Inspect fans on circuit 2 and clean coil."),
            ("A310", "Freeze protection trip", ["Low flow", "Setpoint too low", "Low refrigerant charge"], "Verify flow and setpoint; do not reset more than twice without diagnosing."),
        ],
        "symptoms": [
            ("Ice on suction line / evaporator", "FOULING", ["Low flow", "Low charge"], "Check water flow; certified tech to check charge."),
            ("Oily spots on coil or fittings", "LEAK_FLUID", ["Refrigerant leak (oil travels with refrigerant)"], "Leak-check area with electronic detector; tag circuit."),
        ],
        "parts": [("FRS-FS-02", "Paddle flow switch", 145.00), ("FRS-FAN-30", "Condenser fan motor 30 in", 520.00), ("FRS-STR-4", "Strainer screen 4 in", 88.00)],
    },
    {
        "model_id": "LFT-EF30",
        "type": "electric_forklift",
        "type_name": "Electric Forklift",
        "category": "Material handling",
        "mfr": "LFT",
        "model_name": "LiftMate EF-30 Electric Counterbalance Forklift",
        "image_queries": ["electric forklift", "forklift truck warehouse"],
        "specs": {"capacity_lb": 6000, "lift_height_in": 188, "battery": "48V 750Ah lead-acid", "tires": "cushion", "controller": "LiftCtrl AC"},
        "pm_tasks": [
            ("Daily", "Operator pre-shift checklist: horn, lights, brakes, forks, chains, hydraulic leaks, battery charge."),
            ("Weekly", "Water batteries after charging; check electrolyte level 1/4 in above plates."),
            ("Every 250 h", "Inspect lift chains for elongation (< 3%), lubricate mast, check hydraulic fluid."),
            ("Every 1,000 h", "Replace hydraulic filter, inspect brake wear, check drive motor brushes if applicable."),
        ],
        "fault_codes": [
            ("F18", "Battery low voltage – lift interrupt", ["Battery discharged below 20%"], "Return truck to charger. Do not continue lifting."),
            ("F31", "Traction motor over-temperature", ["Overloading", "Dragging brakes"], "Allow to cool, check brake drag, verify load within capacity."),
            ("F45", "Hydraulic pump contactor fault", ["Welded contactor tips", "Coil failure"], "LOTO battery connector, inspect contactor."),
        ],
        "symptoms": [
            ("Hydraulic oil leaking from mast cylinder", "LEAK_FLUID", ["Worn cylinder seals"], "Tag out truck, replace seal kit LFT-SK-LC."),
            ("Battery terminals with white/green crust", "CORROSION", ["Electrolyte spill, overwatering"], "Neutralize with baking soda solution, clean, apply terminal protector. Wear face shield."),
            ("Fork tip bent or cracked heel", "PHYSICAL_DAMAGE", ["Impact, overloading"], "Remove truck from service immediately; forks must be replaced, never welded."),
        ],
        "parts": [("LFT-SK-LC", "Lift cylinder seal kit", 135.00), ("LFT-HF-01", "Hydraulic return filter", 39.00), ("LFT-CHN-LH", "Lift chain LH1066 (per ft)", 22.00), ("LFT-FRK-48", "Fork 48 in, pair", 780.00)],
    },
    {
        "model_id": "STM-FT150",
        "type": "firetube_boiler",
        "type_name": "Fire-Tube Steam Boiler",
        "category": "Steam & boilers",
        "mfr": "STM",
        "model_name": "SteamCore FT-150 Fire-Tube Boiler",
        "image_queries": ["fire tube boiler", "industrial steam boiler"],
        "specs": {"rating_bhp": 150, "pressure_psi": 150, "fuel": "natural gas / #2 oil", "passes": 3, "controller": "BurnerSafe BMS"},
        "pm_tasks": [
            ("Daily", "Blow down water column and low-water cutoff; record pressure, stack temp and water level."),
            ("Weekly", "Test low-water cutoff by evaporation test; check water treatment levels."),
            ("Annually", "Open and inspect fireside and waterside, clean tubes, inspection by authorized inspector."),
        ],
        "fault_codes": [
            ("LWCO", "Low water cutoff tripped", ["Feedwater pump failure", "Stuck float", "Leaking blowdown valve"], "Do NOT add water to a hot dry boiler. Shut down fuel and let cool; escalate."),
            ("FLM", "Flame failure", ["Dirty scanner", "Gas pressure low", "Pilot issue"], "Clean flame scanner lens, verify gas pressure at train."),
            ("HL-P", "High-limit pressure trip", ["Operating control failure", "Steam demand dropped"], "Investigate operating control before reset; reset requires manual action."),
        ],
        "symptoms": [
            ("Scale or white deposits at fittings", "CORROSION", ["Poor water treatment", "Small leak evaporating"], "Check water chemistry, tighten or replace fitting."),
            ("Steam leak at gasket", "LEAK_FLUID", ["Failed handhole gasket"], "Schedule shutdown; replace gasket STM-GSK-HH."),
        ],
        "parts": [("STM-GSK-HH", "Handhole gasket set", 64.00), ("STM-SCN-01", "UV flame scanner", 690.00), ("STM-GG-01", "Gauge glass kit", 95.00)],
    },
    {
        "model_id": "CVY-BC24",
        "type": "belt_conveyor",
        "type_name": "Belt Conveyor",
        "category": "Material handling",
        "mfr": "CVY",
        "model_name": "ConveyRight BC-24 Troughed Belt Conveyor",
        "image_queries": ["belt conveyor", "industrial conveyor belt"],
        "specs": {"belt_width_in": 24, "length_ft": 120, "speed_fpm": 350, "drive_hp": 15, "belt": "3-ply EP rubber"},
        "pm_tasks": [
            ("Weekly", "Check belt tracking and for spillage; inspect idlers for seized rollers."),
            ("Monthly", "Inspect belt splice and scrapers; lubricate pulley bearings."),
            ("Annually", "Inspect pulley lagging, gearbox oil change, emergency pull-cord test."),
        ],
        "fault_codes": [
            ("ZSS", "Zero-speed switch trip (belt slip)", ["Low belt tension", "Wet / worn lagging", "Overload"], "Check take-up tension and lagging condition, clear material."),
            ("PCS", "Pull-cord stop activated", ["Emergency stop pulled"], "Walk the line, confirm area clear, reset pull-cord switch locally."),
        ],
        "symptoms": [
            ("Belt edge frayed / running off-center", "BELT_WEAR", ["Mistracking", "Misaligned idlers"], "Adjust training idlers; repair frayed edges."),
            ("Seized idler roller with flat spot", "ABNORMAL_NOISE", ["Bearing failure"], "Replace idler roller CVY-IDL-24."),
            ("Missing guard at tail pulley", "SAFETY_HAZARD", ["Guard removed and not replaced"], "Stop conveyor, LOTO, reinstall guard before restart."),
        ],
        "parts": [("CVY-IDL-24", "Troughing idler roller 24 in", 58.00), ("CVY-SCR-24", "Primary belt scraper blade", 145.00), ("CVY-LAG-12", "Pulley lagging strip kit", 210.00)],
    },
    {
        "model_id": "DRV-VF55",
        "type": "variable_frequency_drive",
        "type_name": "Variable Frequency Drive",
        "category": "Drives & controls",
        "mfr": "DRV",
        "model_name": "DriveLogic VF-55 Variable Frequency Drive",
        "image_queries": ["variable frequency drive", "frequency inverter industrial"],
        "specs": {"rating_hp": 75, "input": "480V/3ph", "enclosure": "NEMA 1", "comm": "Modbus TCP", "display": "LCD keypad"},
        "pm_tasks": [
            ("Quarterly", "Clean heatsink and fan inlets with dry compressed air (LOTO, wait 5 min for DC bus discharge)."),
            ("Annually", "Check terminal torque, inspect DC bus capacitors for bulging, review fault log."),
            ("Every 5 years", "Replace cooling fans DRV-FAN-55."),
        ],
        "fault_codes": [
            ("OC1", "Overcurrent during acceleration", ["Accel time too short", "Motor shorted", "Mechanical jam"], "Increase accel ramp, megger motor leads, check load."),
            ("OV2", "DC bus overvoltage during deceleration", ["Decel too fast", "Regenerative load"], "Increase decel time or enable braking resistor."),
            ("OH", "Heatsink over-temperature", ["Blocked fan", "High ambient", "Failed cooling fan"], "Clean heatsink, verify fan runs, check cabinet ventilation."),
            ("GF", "Ground fault", ["Damaged motor cable insulation", "Moisture in motor"], "Megger motor and cable (disconnected from drive)."),
        ],
        "symptoms": [
            ("Burnt smell / scorch marks near terminals", "ELECTRICAL_DAMAGE", ["Loose terminal, arcing"], "De-energize, LOTO, inspect and re-terminate. Replace damaged components."),
            ("Dust-clogged heatsink", "FOULING", ["Dirty environment"], "Clean with dry air; consider filtered enclosure."),
        ],
        "parts": [("DRV-FAN-55", "Cooling fan assembly", 120.00), ("DRV-KPD-01", "LCD keypad", 185.00), ("DRV-BRK-55", "Braking resistor kit", 340.00)],
    },
    {
        "model_id": "MTR-IM40",
        "type": "induction_motor",
        "type_name": "Three-Phase Induction Motor",
        "category": "Rotating equipment",
        "mfr": "MTR",
        "model_name": "Magnatorque IM-40 TEFC Induction Motor",
        "image_queries": ["electric motor industrial", "three phase induction motor"],
        "specs": {"rating_hp": 40, "voltage": "460V/3ph", "speed_rpm": 1780, "frame": "324T", "enclosure": "TEFC", "insulation": "Class F"},
        "pm_tasks": [
            ("Monthly", "Check vibration and bearing temperature; keep cooling fins clear."),
            ("Semi-annually", "Grease bearings per nameplate interval; remove drain plug while greasing."),
            ("Annually", "Insulation resistance test (> 100 MΩ at 500 VDC), check terminal box connections."),
        ],
        "fault_codes": [],
        "symptoms": [
            ("Motor tripping on overload", "OVERHEAT", ["Overload", "Single-phasing", "Low voltage"], "Measure current and voltage on each phase; check for single-phasing."),
            ("Humming but not starting", "ELECTRICAL_DAMAGE", ["Lost phase", "Seized bearing"], "LOTO; check fuses/contacts, rotate shaft by hand."),
            ("Rust on frame and fan cover", "CORROSION", ["Washdown / humid environment"], "Clean and repaint; verify condensate drains are open."),
        ],
        "parts": [("MTR-BRG-6312", "Bearing 6312 C3", 64.00), ("MTR-FAN-324", "Cooling fan 324T frame", 48.00), ("MTR-FC-324", "Fan cover 324T", 72.00)],
    },
]

# Fictional customer sites served by the company.
SITES = [
    {"site_id": "S-001", "customer": "Brightwater Foods", "name": "Brightwater Foods – Dayton Processing Plant", "city": "Dayton", "state": "OH", "lat": 39.7589, "lon": -84.1916, "industry": "Food processing", "connectivity": "good"},
    {"site_id": "S-002", "customer": "Ironvale Metals", "name": "Ironvale Metals – Gary Fabrication", "city": "Gary", "state": "IN", "lat": 41.5934, "lon": -87.3464, "industry": "Metal fabrication", "connectivity": "poor"},
    {"site_id": "S-003", "customer": "Lakeshore Medical Center", "name": "Lakeshore Medical Center – Main Campus", "city": "Cleveland", "state": "OH", "lat": 41.4993, "lon": -81.6944, "industry": "Healthcare", "connectivity": "good"},
    {"site_id": "S-004", "customer": "Summit Logistics", "name": "Summit Logistics – Louisville DC", "city": "Louisville", "state": "KY", "lat": 38.2527, "lon": -85.7585, "industry": "Warehousing", "connectivity": "good"},
    {"site_id": "S-005", "customer": "Redstone Aggregates", "name": "Redstone Aggregates – Quarry 7", "city": "Charleston", "state": "WV", "lat": 38.3498, "lon": -81.6326, "industry": "Mining & aggregates", "connectivity": "offline-prone"},
    {"site_id": "S-006", "customer": "Crestview Data Centers", "name": "Crestview Data Centers – Pittsburgh DC1", "city": "Pittsburgh", "state": "PA", "lat": 40.4406, "lon": -79.9959, "industry": "Data center", "connectivity": "good"},
]

# Which equipment types each site plausibly has, with counts.
SITE_FLEET = {
    "S-001": {"AQF-CP200": 4, "CMP-RS75": 2, "CLM-RTU15": 3, "STM-FT150": 1, "CVY-BC24": 3, "DRV-VF55": 3, "MTR-IM40": 4},
    "S-002": {"CMP-RS75": 3, "CVY-BC24": 2, "LFT-EF30": 4, "DRV-VF55": 2, "MTR-IM40": 3, "CLM-RTU15": 2},
    "S-003": {"VLT-DG500": 2, "FRS-AC200": 2, "STM-FT150": 2, "AQF-CP200": 3, "CLM-RTU15": 4},
    "S-004": {"LFT-EF30": 8, "CLM-RTU15": 6, "CVY-BC24": 4, "VLT-DG500": 1},
    "S-005": {"CVY-BC24": 6, "MTR-IM40": 5, "DRV-VF55": 3, "AQF-CP200": 2, "VLT-DG500": 1, "CMP-RS75": 1},
    "S-006": {"VLT-DG500": 3, "FRS-AC200": 4, "AQF-CP200": 4, "DRV-VF55": 4},
}

# ---------------------------------------------------------------------------
# Demo scope: keep the dataset tiny (4 models, 2 sites, 1 image per model).
# ---------------------------------------------------------------------------
DEMO_MODELS = ["AQF-CP200", "CMP-RS75", "CLM-RTU15", "VLT-DG500"]
MODELS = [m for m in MODELS if m["model_id"] in DEMO_MODELS]
MANUFACTURERS = {k: v for k, v in MANUFACTURERS.items() if k in {m["mfr"] for m in MODELS}}
SITES = [s for s in SITES if s["site_id"] in ("S-001", "S-003")]
SITE_FLEET = {
    "S-001": {"AQF-CP200": 2, "CMP-RS75": 1, "CLM-RTU15": 1},
    "S-003": {"VLT-DG500": 1, "AQF-CP200": 1, "CLM-RTU15": 1},
}

# ---------------------------------------------------------------------------
# Voice notes: what a technician SAID after a job, already transcribed.
# In the app the mic audio goes through Whisper and is stored as text; here the
# transcripts are written by hand. related_chunk = manual section it is about.
# ---------------------------------------------------------------------------
VOICE_NOTES = [
    {"model_id": "AQF-CP200", "related_chunk": "AQF-CP200#symptom-1", "duration_s": 41,
     "text": "Okay so this is pump two, the CP-200. Seal was weeping pretty bad, steady drip, not the normal few drops. "
             "I locked it out, drained the casing and swapped the mechanical seal with the AQF-SK-200 kit. Old seal faces were "
             "scored, looks like it ran dry at some point. Checked coupling alignment before putting it back, it was about four thou "
             "out so I shimmed the motor. Ran it twenty minutes, no leak."},
    {"model_id": "AQF-CP200", "related_chunk": "AQF-CP200#symptom-2", "duration_s": 28,
     "text": "Pump was making that gravel noise on the suction side. Suction strainer was half plugged with scale, cleaned it out, "
             "and somebody had the suction valve throttled so I opened it all the way. Noise went away straight off. "
             "Tell the operators to throttle on the discharge, never the suction."},
    {"model_id": "CMP-RS75", "related_chunk": "CMP-RS75#symptom-1", "duration_s": 37,
     "text": "Compressor one, the RS-75. Guys were getting oil at the air tools. Oil was overfilled, about an inch over the sight glass, "
             "so I drained it down. Scavenge line orifice was gummed up, cleaned that. Separator was at seven thousand hours so I "
             "replaced it, CMP-SEP-75. I'll check the downstream filters next visit."},
    {"model_id": "CMP-RS75", "related_chunk": "CMP-RS75#fault-E01", "duration_s": 33,
     "text": "Tripped on E01 high discharge temp twice this week. Cooler fins were packed with dust and fibre from the packaging line, "
             "blew them out from the inside. Thermal valve tested okay. Discharge temp now sitting around one ninety. "
             "Recommend cleaning the cooler monthly on this one."},
    {"model_id": "CLM-RTU15", "related_chunk": "CLM-RTU15#symptom-1", "duration_s": 30,
     "text": "Water coming through the ceiling in the corridor under rooftop unit three. Condensate trap was full of slime and the "
             "drain line was blocked. Flushed it and put a tablet in the pan. Drain pan itself is fine, no cracks. "
             "Ceiling tiles need replacing, that's facilities, not us."},
    {"model_id": "CLM-RTU15", "related_chunk": "CLM-RTU15#fault-IGN3", "duration_s": 26,
     "text": "RTU wasn't heating, controller showing IGN3. Gas was on and the igniter was glowing. Flame sensor was coated, cleaned it "
             "with emery cloth and it lit first try. If it comes back, replace the sensor, part CLM-FS-01."},
    {"model_id": "VLT-DG500", "related_chunk": "VLT-DG500#fault-FTS", "duration_s": 44,
     "text": "Generator two failed to start on the weekly exercise. Batteries read twelve point one rested, so weak; charger output was "
             "fine. Swapped both batteries, VLT-BAT-31. Fuel filter had just been changed and there was air in the system, so I bled it. "
             "Started fine, ran thirty minutes, no alarms."},
    {"model_id": "VLT-DG500", "related_chunk": "VLT-DG500#symptom-2", "duration_s": 35,
     "text": "Black smoke when it picks up the building load. Air filter restriction indicator was in the red, changed the air filter, "
             "VLT-AF-500. There's also oily residue at the exhaust from running light all the time, so I booked a load bank test "
             "at seventy-five percent for two hours."},
]
