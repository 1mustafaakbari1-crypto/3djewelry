# Shared Knowledge: WebGL PBR & Gemstone Optical Rendering (`agent-01`)

- **Metals Require Studio HDR Reflection:** `MeshStandardMaterial` with `metalness = 1.0` looks flat/dark without `PMREMGenerator` + `RoomEnvironment` / studio softboxes and ACES Filmic tone mapping.
- **Gemstones:** Use `MeshPhysicalMaterial` with `flatShading: true` on faceted cuts, `transmission`, `ior`, `dispersion`, `thickness`, and `attenuationColor`. Explicitly inform users that WebGL screen-space refraction is a real-time preview, not multi-bounce Total Internal Reflection path tracing.
