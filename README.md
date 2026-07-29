# Auk Mini 2 Integration for Home Assistant

Local Bluetooth (BLE) control of the [Auk Mini 2](https://www.auk.com/products/auk-mini-2)
smart garden. No cloud, no account.

## Installation (HACS)

1. In HACS, open **⋮ → Custom repositories** and add
   `https://github.com/FI-153/Auk-Mini-2-Integration-for-Home-Assistant`
   with type **Integration**.
2. Search for **Auk Mini 2** in HACS and download it.
3. Restart Home Assistant — the device is discovered automatically when it is
   in Bluetooth range.

## Entities

Garden light (`select`: full / dim / off) · Light cycle start (`time`) ·
Sync clock (`button`).

> The integration holds the BLE connection, so the Auk app cannot see the
> device while it runs. Disable the config entry to hand the device back to
> the app.

## Acknowledgements

[`xraysight/aukctl`](https://github.com/xraysight/aukctl) (MIT)
reverse-engineered and published the Auk Mini 2 BLE protocol this integration
builds on.

Not affiliated with, endorsed by, or supported by Auk Eco AS.
