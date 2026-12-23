# Laptop disk-unlock candidate and fallback

Status: **candidate only — live boot proof is pending**
(`task:proof-tang-wifi-initramfs`). The config under `state/rootfs/etc/dracut.conf.d/`
and `state/rootfs/usr/lib/bootc/kargs.d/` prepares the initramfs for the proof;
no live boot has passed yet.

## Intended chain

1. **Tang over home Wi-Fi** in the initramfs with a short timeout.
2. **YubiKey FIDO2 PIN + touch**.
3. **offline recovery passphrase**.

No TPM2 token or package is configured. The three-layer desktop sysext plane
does not participate in disk unlock.

## Live input and secret handoff

The home Wi-Fi NetworkManager keyfile is represented only by the placeholder
template `state/luks/home-wifi.nmconnection.template`. The operator supplies the real
SSID and PSK from the existing secret/recovery-kit handoff at live proof time,
writes the rendered keyfile root-only (`0600`) at
`/etc/NetworkManager/system-connections/home-wifi.nmconnection`, rebuilds the
initramfs/derives the proof image, and never commits the value or its
ciphertext to the laptop unit. The Tang advert thumbprint is taken from the
Tang host bootstrap/handoff, never printed into this repository.

## Fallback (owner-approved if live proof fails)

If Tang over Wi-Fi cannot be proven usable within the boot budget, drop Tang
enrollment on the laptop and keep **FIDO2 PIN + touch, then offline recovery
passphrase**, still with no TPM2. Remove the Tang keyslot with
`clevis luks unbind` and the candidate dracut/NetworkManager pieces before
relying on the fallback.
