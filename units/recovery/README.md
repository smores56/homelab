# recovery

The offline recovery reader carried by the edge image: the encrypted secrets
blob, the core reader, snapshot path mapping and the loopback HTTP service.

The package is installed as `homelab.recovery`; `cryptography` is the runtime
dependency and `zxcvbn` is a dev/operator dependency for generating a blob.
