import json
import pandas as pd
from datetime import datetime

# Load your Takeout JSON file
with open("Location History.json", "r", encoding="utf-8") as f:
    data = json.load(f)

# Extract timeline objects
locations = data["locations"]

# Convert to DataFrame
records = []
for loc in locations:
    ts = int(loc["timestampMs"]) / 1000
    dt = datetime.utcfromtimestamp(ts)
    lat = loc["latitudeE7"] / 1e7
    lng = loc["longitudeE7"] / 1e7
    records.append([dt, lat, lng])

df = pd.DataFrame(records, columns=["datetime", "latitude", "longitude"])

# Filter between 1 July – 30 July 2024
start = datetime(2024, 7, 1)
end = datetime(2024, 7, 31, 23, 59, 59)
july_data = df[(df["datetime"] >= start) & (df["datetime"] <= end)]

# Save to Excel
july_data.to_excel("July_2024_Location.xlsx", index=False)

print("Filtered data saved to July_2024_Location.xlsx")
