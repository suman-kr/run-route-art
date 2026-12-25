# run-route-art

A just-for-fun agent skill. Upload an Apple Fitness/Health or Strava image of a run or walk, describe a shape (tree, heart, letter), and get that shape as a GPS-style trail with your recorded distance, pace and time.

Output: SVG, PNG, GIF or MP4. The stats can't be edited, and the route is decorative.

## Install

```bash
npx skills add suman-kr/run-route-art -g -a claude-code
```

Leave out `-g` to install it only in the current project.

## Requirements

- Python 3 with `pip install cairosvg fonttools numpy pillow opencv-python-headless`
- `tesseract`, to read the numbers from the image independently
- `ffmpeg`, for video only

On a Mac: `brew install cairo tesseract ffmpeg`

## Use

Share an activity image and say, for example, "make this a heart" or "make a story video of this as a Christmas tree".

## Update

```bash
npx skills update run-route-art -g
```

## Credits

Text uses the Inter font, under the SIL Open Font License (`skills/run-route-art/assets/Inter-LICENSE.txt`). Not affiliated with Apple or Strava.
