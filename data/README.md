Station names and three-letter codes are extracted from Office of Rail and Road,
Table 1410, Estimates of station usage, April 2024 to March 2025.
Downloaded 9 September 2026. 2,589 distinct station codes.

Source: https://dataportal.orr.gov.uk/station-usage
CSV: https://dataportal.orr.gov.uk/media/1909/table-1410-passenger-entries-and-exits-and-interchanges-by-station.csv

Contains public sector information licensed under the Open Government Licence v3.0.
https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/

This is an annual reference snapshot, not an up-to-date list of station openings
and closures. Only station names and codes are included, not usage statistics.

Regenerate from a downloaded replacement CSV:
python3 tools/import_stations.py /path/to/table-1410.csv data/stations.json
