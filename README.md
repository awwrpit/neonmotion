# Neon Motion

Draw neon trails with your hands, a mouse, or a touchscreen. Trails keep moving as they fade, and opening your palm sends out sparks. Your camera feed is processed on your device.

## Browser

Open the hosted app in a recent browser on a phone, tablet, or computer. **Demo** works with touch or mouse. Choose **Use camera** for hand tracking. Camera access needs HTTPS or localhost and your permission.

To run the browser version locally, serve `docs/`:

```sh
python3 -m http.server 8000 --directory docs
```

On Windows, use `py` in place of `python3`. Open [localhost:8000](http://localhost:8000). For GitHub Pages, publish `main` from `/docs`.

| Gesture | What it does |
| --- | --- |
| Pinch thumb and index | Draw |
| Move a two-finger V | Erase |
| Open your palm | Send out sparks |
| Hold a color pose for one second | Select a numbered swatch |

Show the matching finger count for colors 1–5. For 2, spread your thumb and index finger. Use both hands for 6 and 7, or use thumb + pinky for Coral and index + pinky for Rainbow. You can also tap or click a swatch.

## Desktop

The [Python app](desktop/README.md) runs on Windows x64, macOS Apple silicon, and Linux x64. Keep `desktop/` and `docs/` together so both versions can use the bundled hand model.

## License

[MIT](LICENSE) for Neon Motion. [Apache 2.0](docs/vision/LICENSE.txt) for MediaPipe and the hand model. [Third-party notices](THIRD_PARTY_NOTICES.md)
