# Changelog

## 0.2.0

- A market with fewer than `min_model_country` (60) labelled salaries is estimated from its
  own salaries only (medians by level), at low confidence. Before, the model pulled a small
  market (Malaysia) towards the big one (Singapore).

## 0.1.0
- Initial scaffold.
