"""Flood-affected Brisbane suburbs (approximate centre points) used for map pins.

The same list is used by the frontend dropdown (services/frontend/html/app.js).
"""
SUBURBS = {
    "Albion": (-27.4319, 153.0420),
    "Auchenflower": (-27.4747, 152.9958),
    "Brisbane City": (-27.4698, 153.0251),
    "Bulimba": (-27.4527, 153.0577),
    "Chelmer": (-27.5150, 152.9741),
    "Fairfield": (-27.5076, 153.0233),
    "Fig Tree Pocket": (-27.5276, 152.9625),
    "Goodna": (-27.6106, 152.8996),
    "Graceville": (-27.5225, 152.9814),
    "Hamilton": (-27.4385, 153.0640),
    "Indooroopilly": (-27.5000, 152.9750),
    "Jindalee": (-27.5340, 152.9390),
    "Kedron": (-27.4038, 153.0294),
    "Milton": (-27.4706, 153.0028),
    "Moorooka": (-27.5341, 153.0249),
    "New Farm": (-27.4673, 153.0498),
    "Newstead": (-27.4472, 153.0457),
    "Oxley": (-27.5528, 152.9757),
    "Rocklea": (-27.5450, 153.0010),
    "Sherwood": (-27.5326, 152.9783),
    "St Lucia": (-27.4975, 153.0137),
    "Toowong": (-27.4848, 152.9925),
    "West End": (-27.4820, 153.0090),
    "Windsor": (-27.4342, 153.0285),
    "Yeronga": (-27.5172, 153.0175),
}


def valid_suburb(name):
    return name in SUBURBS
