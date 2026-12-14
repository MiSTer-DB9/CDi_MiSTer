# Changelog for stable releases

## Changes from `CDi_20260502` to `CDi_20261214`

- Added Subchannel R..W support. CD+G tested.
  - Supports .sub or .cdg files with .cue/.bin pair or .chd
- Added SNAC (Serial Native Accessory Converter) support for Ir sensor and wired controllers (currently front port only)
- SCC68070: Fix address calculation during user mode
  - SoC peripherals only accessible in supervisor mode now
  - Fixes "Compton's Interactive Encyclopedia (1995)", which stores additional data in the highest byte of some addresses
- FMA: Added support for MPEG-1 Audio Layer I
  - Fixes lack of audio with some AIMS discs
- FMA: Avoid false positives during frame header search
  - Fixes decoding issues (drop outs) with MPEG Audio of "Chaos Control (Germany)"
- CDIC: Fixed behavior during AUDCTL reset
  - Fixes audio map playback not starting again when frequently pausing and resuming in "Chaos Control"
- MCD212: Increased memory bandwidth of ICA units to match specification
  - Fixes vertical bouncing with "Litil Divil" when running in 60 Hz mode
- CDIC: Fixed CDDA buffer selection
  - Fixed audio when playing certain tracks on "INXS - Listen Like Thieves (USA)"
- CDIC: Limit out of range filter parameters
  - Fixes audio pop at the end of the bar intro cutscene in "Burn:Cycle (USA Europe)"
- FMV: Separate chroma and luma stride
  - Fixes wrong stride with photos from "Uncover Featuring Tatjana"
- CD Cache: Stabilizing possible edge case with physical CD drives
- Added OSD option to manipulate audio mixing
  - VMPEG only, CDIC only, or only one side of VMPEG?
  - The choice is yours, as long as you have enough Rubees
- CDIC: Fixed data corruption during Pause and Resume
  - CMD24 implementation now more accurate. Immediate stop of disc read
  - Fixes graphical corruption during MPEG footage of "Chaos Control"
- FMV: Full-range BT.601 color conversion
  - According to measured values from real hardware
- MCD212: "Black level" mixing and contribution factor fixes (thx to CD-i Fan)
- MCD212: Optional 8 bit color depth instead of 6
- Added Gamma correction support according to MiSTer standard
  - Removal of the now obsolete custom RGB Scale menu item
- MCD212: Stabilize video signal in edge cases
  - A reset of the machine no longer forces the scaler or TV to resync
- Replicate button layout of the 22ER9017 Touchpad as default
- MCD212: Matched memory bandwidth against real hardware
- VMPEG: Full rewrite of timing behavior
  - Too much to list here. DVC accuracy improved


## Changes from `CDi_20250626` to `CDi_20260502`

- Unstable DVC now integrated into a stable release
  - DVC implementation equals CDi_cdmountreset.rbf + GOP fix for Addams Family Disc 2
- CDIC: Added CD sector cache
  - Catches problems caused by short HPS stalls
- CDIC: Fixed reading offset of ADPCM sound parameters
  - Fixes menu sound effect of "Golf Tips"
- MCD212: Fixed switch from CLUT to DYUV without VSR reload
  - Fixes graphical corruption during fade transition in "Lost Eden"
- MCD212: Fixes OFF coding
  - Fixes graphical corruption in "David and Goliath"
- SERVO: Fixed disc type according to actual hardware (210/05)
  - Required for the vcd module to even attempt detecting a VCD medium


## Changes from `CDi_20250614` to `CDi_20250626`

- MCD212: Ignore FT2 when FT1 is 0
  Fixes graphics corruption in Plunderball
- Fix config string syntax (thx to Sorg)
  Fixes build date in OSD
- MCD212: Add cursor blinking feature
  Fixes hardware cursor behavior with
  "Sandy's Circus Adventure" and the "Validation Disc"
- Added vertical crop
  Cuts 5 pixels at top/bottom to allow integer scaling with PAL resolution
