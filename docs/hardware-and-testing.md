# Hardware and demonstration — 11 December 2026
ESP32-WROOM-32 30-pin, breadboard, capacitive soil moisture sensor v2.0, BMP280, BH1750, SSD1306 128x64 four-pin OLED, jumper wires and USB data cable.

| Module | VCC | GND | SDA | SCL | Other |
|---|---|---|---|---|---|
| Soil sensor | 3V3 | GND | — | — | AOUT GPIO34 |
| BMP280 | 3V3 | GND | GPIO21 | GPIO22 | CSB 3V3, SDO GND if present |
| BH1750 | 3V3 | GND | GPIO21 | GPIO22 | ADDR GND if present |
| OLED | 3V3 | GND | GPIO21 | GPIO22 | — |

All I2C devices share the data/clock bus. Use common ground. Disconnect USB before rewiring. Keep moisture probe electronics dry. No additional resistors required if module pull-ups are sufficient. ESP32 Dev Module, USB COM14 on the test laptop, 115200 baud, CPU 240 MHz, flash 80 MHz. Arduino libraries: Adafruit GFX, SSD1306, BMP280, BusIO, Unified Sensor, BH1750 by Christopher Laws; ArduinoJson v7 for cloud.

## Calibration
Measured provisional air/water reference endpoints: dry=3258 (air), wet=1086 (water), span=2172 ADC counts. Previous assumed endpoints were 3000 and 1300. See data/calibration-observations.csv for screenshot readings and recalculated indices. Keep the soil-specific calibrated flag false until dry and moist drained potting-mix references have been validated. The air/water test does not establish volumetric water content or a watering threshold. Relative index = 100*(dry-raw)/(dry-wet), clamped 0–100. Not volumetric water content. Use the same dry and thoroughly moistened/drained potting mix at equal depth and packing. Wait for stability, repeat, record endpoints and enter them in the dashboard. Do not repeatedly water Jade for demos. The observed before/after readings prove response, not calibration. The user also reported a later 33% reading.

## Live demonstration
1. Dry and moist soil cups; record ADC and OLED change.
2. Cover/uncover BH1750 and use a lamp; record lux.
3. Warm BMP280 gently with nearby hands; observe temperature. No flame or direct heat.
4. Show cloud latest reading, historical graph and watering log; change species with a new specimen ID and confirm ESP32 receives configuration. Historical data remains tied to old specimen IDs.
5. Disconnect Wi-Fi; observe local sensing continues and dashboard becomes stale. Reconnect and observe uploads resume. Offline history backfill is not implemented.

Jade is a succulent: allow soil to dry between watering, avoid waterlogging. Darkness at night is normal. The firmware's low-light message is instantaneous, not a recommendation to turn on a lamp at night. BMP280 does not measure humidity; no nutrient or biological health measurements are claimed. Thresholds are demonstration heuristics only.
