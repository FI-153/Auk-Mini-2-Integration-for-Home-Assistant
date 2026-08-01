# Auk Mini 2 Integration for Home Assistant

<img src="custom_components/auk_mini2/brand/logo.png" alt="AUK logo" width="225">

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

Auk Mini 2 (`light`: on / off, restores the last intensity) ·
Light mode (`select`: auto / full / dim) · Light cycle start (`time`) ·
Light cycle finish (`time`) · Light cycle progress (`sensor`: %) ·
Next light on / Next light off (`sensor`) ·
Growth mode (`select`: Herbs & Salads / Fruit & Veggies / Slow) ·
Sync clock (`button`) · Clock drift (`sensor`, diagnostic).

## Pairing with the Auk app

If the device is already registered in the Auk app, the integration cannot
find or connect to it. In the app, go to **Settings → Remove Device**, then
add the device in Home Assistant — all commands will work. You can then
re-add the device in the Auk app; both the app and Home Assistant stay
connected at the same time.

## Acknowledgements

[`xraysight/aukctl`](https://github.com/xraysight/aukctl) (MIT)
reverse-engineered and published the Auk Mini 2 BLE protocol this integration
builds on.

Not affiliated with, endorsed by, or supported by Auk Eco AS.
