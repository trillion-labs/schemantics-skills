# Kinds for `kind`

<!-- Generated from src/schemantics_skills/reader/ontology.py (adapted from pid-to-kg, MIT). Do not edit by hand. -->

Use one of these for an item's `kind`. Each maps to a DEXPI 2.0.1 class. If nothing fits, use the closest one or `other`, and put the printed description in `name`.

## Equipment

| kind | DEXPI class |
|---|---|
| `tank` | Tank |
| `vessel` | Vessel |
| `pressure_vessel` | PressureVessel |
| `pump` | Pump |
| `centrifugal_pump` | CentrifugalPump |
| `positive_displacement_pump` | ReciprocatingPump |
| `metering_pump` | ReciprocatingPump |
| `slurry_pump` | CentrifugalPump |
| `sump_pump` | CentrifugalPump |
| `compressor` | Compressor |
| `blower` | Blower |
| `fan` | Fan |
| `heat_exchanger` | HeatExchanger |
| `cooler` | HeatExchanger |
| `heater` | HeatExchanger |
| `boiler` | Boiler |
| `furnace` | Furnace |
| `column` | ProcessColumn |
| `reactor` | Vessel |
| `agitated_tank` | Tank |
| `agitator` | Agitator |
| `mixer` | Mixer |
| `static_mixer` | StaticMixer |
| `filter` | Filter |
| `filter_press` | Filter |
| `membrane_filter` | Filter |
| `strainer_unit` | Filter |
| `screen` | Sieve |
| `cyclone` | MechanicalSeparator |
| `hydrocyclone` | MechanicalSeparator |
| `separator` | Separator |
| `clarifier` | Separator |
| `thickener` | Separator |
| `flotation_cell` | Separator |
| `centrifuge` | Centrifuge |
| `dryer` | Dryer |
| `mill` | Mill |
| `crusher` | Crusher |
| `conveyor` | Conveyor |
| `feeder` | Feeder |
| `hopper` | Silo |
| `bin` | Silo |
| `silo` | Silo |
| `sump` | Tank |
| `pond` | Tank |
| `box` | Tank |
| `electrowinning_cell` | Vessel |
| `kiln` | Furnace |
| `scrubber` | ScrubbingSeparator |
| `ion_exchange` | ProcessColumn |
| `uv_unit` | UnclassifiedEquipment |
| `sampler` | UnclassifiedEquipment |
| `package_unit` | UnclassifiedEquipment |
| `motor` | Motor |
| `other` | UnclassifiedEquipment |

## Valves and in-line components

| kind | DEXPI class |
|---|---|
| `manual_valve` | OperatedValve |
| `gate_valve` | GateValve |
| `globe_valve` | GlobeValve |
| `ball_valve` | BallValve |
| `butterfly_valve` | ButterflyValve |
| `plug_valve` | PlugValve |
| `knife_gate_valve` | GateValve |
| `diaphragm_valve` | OperatedValve |
| `pinch_valve` | OperatedValve |
| `needle_valve` | NeedleValve |
| `three_way_valve` | OperatedValve |
| `check_valve` | CheckValve |
| `backflow_preventer` | CheckValve |
| `control_valve` | OperatedValve |
| `on_off_valve` | OperatedValve |
| `solenoid_valve` | OperatedValve |
| `motor_operated_valve` | OperatedValve |
| `pressure_regulator` | OperatedValve |
| `relief_valve` | SafetyValveOrFitting |
| `rupture_disc` | RuptureDisc |
| `vacuum_breaker` | SafetyValveOrFitting |
| `strainer` | Strainer |
| `filter` | UnclassifiedPipingComponent |
| `reducer` | PipeReducer |
| `spec_break` | PropertyBreak |
| `blind` | BlindFlange |
| `spectacle_blind` | LineBlind |
| `flexible_hose` | Hose |
| `expansion_joint` | Compensator |
| `sight_glass` | SightGlass |
| `steam_trap` | SteamTrap |
| `flame_arrestor` | FlameArrestor |
| `sample_point` | UnclassifiedPipingComponent |
| `drain` | UnclassifiedPipingComponent |
| `vent` | UnclassifiedPipingComponent |
| `quick_connect` | UnclassifiedPipingComponent |
| `tee` | PipeTee |
| `other` | UnclassifiedPipingComponent |
