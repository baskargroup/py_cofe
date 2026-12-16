# Sample data

Copied from the MATLAB version of COFE, https://github.com/znjubery/Cofe.

- `sampleinput/`: 8 photos of maize roots and the annotation file. The annotation uses the first
  4 photos (2 plants).
- `sampleoutput/`: what MATLAB COFE made from them, with its 2023 colour rule and 25 pixels per cm.
  The tests compare `py_cofe` with these files. The scale is a setting of that run, not the true
  scale of the photos, so do not read its lengths as real centimetres.
