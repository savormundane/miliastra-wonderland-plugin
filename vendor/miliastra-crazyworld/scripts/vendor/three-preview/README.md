# Offline preview runtime

`viewer.min.js` contains Three.js 0.170.0, OrbitControls and GLTFLoader (MIT).
The exporter includes the runtime and its license in every generated HTML file.

To regenerate, place `entry.js` in a temporary directory, then run the following
commands there. Copy the generated bundle and `node_modules/three/LICENSE` back
alongside this file.

```sh
npm install --no-save three@0.170.0 esbuild@0.25.12
npx --no-install esbuild entry.js --bundle --minify --format=iife --global-name=MiliastraViewer --outfile=viewer.min.js
```
