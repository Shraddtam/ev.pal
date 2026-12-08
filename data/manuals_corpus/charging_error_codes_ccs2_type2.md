---
title: Public & Home EV Charging Error Codes (CCS2, Type-2 & Bharat AC/DC)
last_verified: 2026-12-08
disclaimer: Reference troubleshooting guide based on standard Indian EVSE (CCS2 / IEC 61851 / Type-2) behavior. Always follow your OEM service manual for high-voltage faults.
---

# Public & Home EV Charging Error Codes

## Earthing / Ground Fault on Home 15A or 7.2 kW Wallbox
If a portable 15A charger or 7.2 kW AC wallbox flashes a red Fault / Ground LED and refuses to start charging, the most common cause in Indian homes is missing or high-resistance earthing (> 5 ohms) or neutral-to-earth voltage (> 3–5 V). Do not use ungrounded extension cords or two-pin adapters. Have a licensed electrician verify earthing resistance and dedicated 16A/32A MCB + RCCB protection.

## CCS2 DC Fast Charger Handshake Timeout or Communication Error
When a public CCS2 DC charger shows "Communication Error", "CP/PP Timeout", or aborts at 0%:
1. Inspect the CCS2 port pins for dust, moisture, or bent control-pilot (CP) pins.
2. Firmly support the heavy liquid-cooled CCS2 gun upward for the first 10 seconds until the locking solenoid clicks cleanly.
3. Lock the vehicle doors and wait 60 seconds before retrying, or switch to the second gun/bay.

## High-Temperature Charging Derating or Cutoff (>40°C Ambient)
During Indian summers above 40°C, both DC fast chargers and vehicle Battery Management Systems (BMS) may throttle power or stop charging around 80% SOC to protect cell longevity. Let the vehicle rest in shade for 15–20 minutes, keep cabin AC off during DC sessions if thermal throttling triggers, and log the ambient temperature and charger ID if repeated cutoffs occur.

## Connector Stuck / Gun Won't Unlock After Charging
If a Type-2 or CCS2 gun remains locked after stopping a session:
1. Ensure the session is stopped from the charger app/screen or emergency stop is not needed; press the vehicle key-fob unlock button twice.
2. Check your vehicle's boot or under-bonnet manual mechanical lock-release cable (consult the OEM owner's manual before pulling).
