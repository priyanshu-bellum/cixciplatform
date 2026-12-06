"""US ZIP code to state check at order intake (TASK-048).

Vendors validate that a ZIP belongs to the shipping state (Balaji: "postal_code 20176 is
in VA, not VT") and refuse the order after CIXCI accepted it. The USPS assigns 3-digit ZIP
prefixes to one state; the few ZIPs that serve two states are listed as exceptions so a
real address is never refused. A prefix not listed is not judged.
"""

# (first prefix, last prefix, states allowed)
PREFIX_RANGES = (
    (5, 5, 'NY'), (6, 7, 'PR'), (8, 8, 'VI'), (9, 9, 'PR'), (10, 27, 'MA'), (28, 29, 'RI'), (30, 38, 'NH'),
    (39, 49, 'ME'), (50, 54, 'VT'), (55, 55, 'MA'), (56, 59, 'VT'), (60, 69, 'CT'), (70, 89, 'NJ'), (90, 98, 'AE'),
    (100, 149, 'NY'), (150, 196, 'PA'), (197, 199, 'DE'), (200, 200, 'DC'), (201, 201, 'VA'), (202, 205, 'DC'),
    (206, 219, 'MD'), (220, 246, 'VA'), (247, 268, 'WV'), (270, 289, 'NC'), (290, 299, 'SC'), (300, 319, 'GA'),
    (320, 339, 'FL'), (340, 340, 'AA'), (341, 349, 'FL'), (350, 369, 'AL'), (370, 385, 'TN'), (386, 397, 'MS'),
    (398, 399, 'GA'), (400, 427, 'KY'), (430, 459, 'OH'), (460, 479, 'IN'), (480, 499, 'MI'), (500, 528, 'IA'),
    (530, 549, 'WI'), (550, 567, 'MN'), (569, 569, 'DC'), (570, 577, 'SD'), (580, 588, 'ND'), (590, 599, 'MT'),
    (600, 629, 'IL'), (630, 658, 'MO'), (660, 679, 'KS'), (680, 693, 'NE'), (700, 714, 'LA'), (716, 729, 'AR'),
    (730, 731, 'OK'), (733, 733, 'TX'), (734, 749, 'OK'), (750, 799, 'TX'), (800, 816, 'CO'), (820, 831, 'WY'),
    (832, 838, 'ID'), (840, 847, 'UT'), (850, 865, 'AZ'), (870, 884, 'NM'), (885, 885, 'TX'), (889, 898, 'NV'),
    (900, 961, 'CA'), (962, 966, 'AP'), (967, 968, 'HI'), (969, 969, 'GU MP PW FM MH'), (970, 979, 'OR'),
    (980, 994, 'WA'), (995, 999, 'AK'),
)

# ZIPs that serve addresses in more than one state (or outside their prefix's state).
SHARED_ZIPS = {
    '03579': 'ME NH', '06390': 'CT NY', '20588': 'DC MD', '24604': 'VA WV', '42223': 'KY TN', '57724': 'MT SD',
    '59221': 'MT ND', '68719': 'NE SD', '71749': 'AR LA', '73949': 'OK TX', '81137': 'CO NM', '82063': 'CO WY',
    '83120': 'ID WY', '83414': 'ID WY', '84034': 'NV UT', '84536': 'AZ UT', '86504': 'AZ NM', '86514': 'AZ NM',
    '86515': 'AZ NM', '86535': 'AZ NM', '86538': 'AZ NM', '86544': 'AZ NM', '86545': 'AZ NM', '86547': 'AZ NM',
    '86556': 'AZ NM', '88063': 'NM TX', '89010': 'CA NV', '89019': 'CA NV', '89060': 'CA NV', '89061': 'CA NV',
    '89439': 'CA NV', '96799': 'AS HI', '97635': 'CA OR', '99362': 'OR WA',
}

MILITARY = {'AA', 'AE', 'AP'}


def zip_states(zip_code):
    """States a ZIP may belong to, or an empty set when the prefix is not assigned/known."""
    five = str(zip_code or '').strip()[:5]
    if len(five) != 5 or not five.isdigit():
        return set()
    if five in SHARED_ZIPS:
        return set(SHARED_ZIPS[five].split())
    prefix = int(five[:3])
    for low, high, states in PREFIX_RANGES:
        if low <= prefix <= high:
            return set(states.split())
    return set()


def valid_state_codes():
    from apps.integration.order_dispatch import US_STATE_CODES
    return set(US_STATE_CODES.values()) | MILITARY | {'PW', 'FM', 'MH'}


def state_zip_errors(state, zip_code):
    """Field errors when the state is not a US state or the ZIP belongs to another state."""
    from apps.integration.order_dispatch import us_state_code
    code = us_state_code(state)
    if code not in valid_state_codes():
        return {'state': [f"Unknown US state '{state}'. Use the 2-letter code (e.g. TX) or the full state name."]}
    allowed = zip_states(zip_code)
    if allowed and code not in allowed:
        return {'zip_code': [f"Zip code {str(zip_code).strip()} is in {' or '.join(sorted(allowed))}, not {code}."]}
    return {}
