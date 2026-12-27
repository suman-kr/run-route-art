# run-route-art

A just-for-fun agent skill. Upload an Apple Fitness/Health or Strava image of a run or walk, describe a shape (tree, heart, letter), and get that shape as a GPS-style trail with your recorded distance, pace and time.

Output: SVG, PNG, GIF or MP4. The stats can't be edited, and the route is decorative.

## Examples

All of these were made from one Strava image. Only the shape and background change; the stats stay the same.

| Animated, night map | Day map | Night map |
|:---:|:---:|:---:|
| <img src="docs/images/tree-night-map.gif" width="240" alt="Animated tree-shaped route drawing itself on a dark city map"> | <img src="docs/images/tree-day-map.png" width="240" alt="Tree-shaped route on a light city map"> | <img src="docs/images/tree-night-map.png" width="240" alt="Tree-shaped route on a dark city map"> |

| Heart, day map | Star, plain background |
|:---:|:---:|
| <img src="docs/images/heart-day-map.png" width="240" alt="Heart-shaped route on a light city map"> | <img src="docs/images/star-plain.png" width="240" alt="Star-shaped route on a white background"> |

## Backgrounds

- **Plain (default):** transparent SVG, PNG and GIF, for placing over your own photo. Videos get a white background.
- **Day map:** a light flat city with streets, buildings, parks and a river. Say "use the day map".
- **Night map:** the same style in dark blue. Say "use the night map".
- **Your own:** give a colour or a photo.

The cities are invented and built around your route, so the trail follows a street and never cuts through a building or park. They don't show a real place.

## Use it in the Claude app (phone or computer)

Set it up once in a browser, then use it on your phone. It works on free accounts too.

**Set up**

1. Download [run-route-art.zip](https://github.com/suman-kr/run-route-art/releases/download/latest/run-route-art.zip). Don't unzip it.
2. Sign in at [claude.ai](https://claude.ai) in a browser. A computer is easiest.
3. Turn on code execution in **Settings > Capabilities**. It may be called "Create and edit files".
4. Go to [claude.ai/plugins](https://claude.ai/plugins), choose **Add > Upload plugin** and pick the ZIP. If you see **Customize** in the sidebar instead, use **Customize > Skills > + > Create skill > Upload a skill**.

**On your phone**

1. Open the Claude app, signed in to the same account.
2. Start a new chat and attach your Apple Fitness/Health or Strava image. It must show distance, pace and time.
3. Type "Use run-route-art to make this a heart", or any other shape. For Instagram or WhatsApp, ask for a story video.
4. Save the PNG or MP4 to your phone and post it.

If Claude doesn't use the skill, start a new chat and mention `run-route-art` by name. To get a newer version, download the ZIP and upload it again. Menu names can change.

## Install for Claude Code

This installs the skill for Claude Code on your computer. It doesn't add it to the Claude phone app.

```bash
npx skills add suman-kr/run-route-art -g -a claude-code
```

Leave out `-g` to install it only in the current project.

## Requirements

Only needed for the Claude Code install:

- Python 3 with `pip install cairosvg fonttools numpy pillow shapely opencv-python-headless`
- `tesseract`, to read the numbers from the image independently
- `ffmpeg`, for video only

On a Mac: `brew install cairo tesseract ffmpeg`

## Use

Share an activity image and say, for example, "make this a heart" or "make a story video of this as a Christmas tree".

## Update

```bash
npx skills update run-route-art -g
```

## Releasing

Every push to `master` runs a GitHub Actions job that builds `run-route-art.zip` and attaches it to the [latest release](https://github.com/suman-kr/run-route-art/releases/tag/latest). Don't commit the ZIP.

## Credits

Text uses the Inter font, under the SIL Open Font License (`skills/run-route-art/assets/Inter-LICENSE.txt`). Not affiliated with Apple or Strava.
