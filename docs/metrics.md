# Salary normalization notes

Salary values are stored as independent rows per contract and gross/net type.
Hourly, daily, and yearly values are normalized using 168 hours per month,
21 working days per month, and 12 months per year. Non-PLN source amounts are
converted with the NBP Table A rate effective on the collection date, cached
in `fx_rates`. Weekends and holidays use the latest earlier published rate.

When the source omits the gross/net flag, B2B is recorded as `net_plus_vat` and
UoP (employment contract) as `gross`, following common Polish job-board
conventions. Other contracts remain `unknown` unless the response specifies
gross or net.
