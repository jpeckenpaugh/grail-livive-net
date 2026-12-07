# Vendored Three.js

- Version: `0.170.0`
- Source: <https://unpkg.com/three@0.170.0/>
- Files:
  - `three.module.js` — `build/three.module.js`
  - `addons/controls/OrbitControls.js` — `examples/jsm/controls/OrbitControls.js`
  - `LICENSE` — Three.js MIT licence

`index.html` maps the bare `three` and `three/addons/` specifiers here with an
import map. The Atlas view imports these files lazily; no CDN is used at runtime.
