# Schema notes: rets_property and california_sold

Field-usage notes for the two MLS tables in the `idx_exchange` MySQL database, based on the handbook's schema
reference and checked against the actual export. Findings that differ from the handbook are marked **Data note**.

## Overview

| Table | Rows | Columns | What it holds |
|---|---|---|---|
| `rets_property` | 55,212 | 126 | Active California residential listings |
| `california_sold` | 98,552 | 46 | Closed residential sales, March 18 to September 17, 2026 |

**Data note:** the handbook describes about 667,000 records, sold data from 2021 to 2025, and "130+" listing
fields. This export has about 154,000 rows, about six months of sales, and 126 listing columns.

## california_sold column list

`california_sold` has 46 columns. In table order: ListingKey, ViewYN, WaterfrontYN, BasementYN, PoolPrivateYN, OriginalListPrice, CloseDate, ClosePrice, ListAgentFirstName, ListAgentLastName, Latitude, Longitude, UnparsedAddress, PropertyType, LivingArea, ListPrice, DaysOnMarket, ListOfficeName, BuyerOfficeName, ListAgentFullName, BuyerAgentFirstName, BuyerAgentLastName, AttachedGarageYN, ParkingTotal, PropertySubType, LotSizeAcres, SubdivisionName, YearBuilt, BathroomsTotalInteger, City, BedroomsTotal, PurchaseContractDate, ListingContractDate, StateOrProvince, MiddleOrJuniorSchool, FireplaceYN, Stories, HighSchool, Levels, MainLevelBedrooms, NewConstructionYN, GarageSpaces, HighSchoolDistrict, PostalCode, AssociationFee, LotSizeSquareFeet.

## How the tables relate

The handbook's join, `CAST(rets_property.L_ListingID AS UNSIGNED) = california_sold.ListingKey`, matches
**0 rows** in this export, so an active listing cannot be linked to a sale of the same home. The tables are linked
by area instead: `rets_property.L_City` = `california_sold.City` (846 cities in common) and
`L_Zip` = `PostalCode`. Sold comps, market stats, and price checks all work this way.

## rets_property: active listings

Most search fields use IDX's legacy names (prefixes `L_`, `LM_`, `LA1_`, `LO1_`) rather than RESO names.

| Column | Meaning | Usage notes |
|---|---|---|
| `L_ListingID` | MLS system listing ID | Unique key used across the project. **Data note:** 3 IDs appear twice (duplicate rows with the same price). |
| `L_DisplayId` | MLS number shown on portals | Shown as "MLS#" on listing cards. |
| `L_Address` | Street address | 135 listings have no address. |
| `L_City` | City | Indexed. 979 distinct cities. City names in user requests are matched to this list, including typos. |
| `L_Zip` | ZIP code | Indexed. |
| `L_Class` | Property class | **Data note:** always `Residential` in this export. |
| `L_Type_` | Property subtype | Indexed. SingleFamilyResidence (37,561), Condominium (11,820), Townhouse (3,193), ManufacturedOnLand, Duplex, Cabin, StockCooperative, Triplex, MixedUse, MobileHome, Quadruplex, ManufacturedHome, and a few Timeshare/BoatSlip rows. |
| `L_Keyword2` | Bedrooms | Bedroom filter (`min_beds`). 104 nulls. |
| `LM_Dec_3` | Bathrooms (allows halves, e.g. 2.5) | Bathroom filter. |
| `L_SystemPrice` | Current list price | Price filters and sorting. **Data note:** 61 listings under $50,000 are timeshares or typos (e.g. a house at $1,345); searches skip anything under $10,000. |
| `LM_Int2_3` | Finished square feet | Size filter; 204 listings have none. |
| `L_Keyword1` | Lot size as text | Use `LotSizeSquareFeet` / `LotSizeAcres` for numbers. |
| `LMD_MP_Latitude`, `LMD_MP_Longitude` | Coordinates | Returned with search results. |
| `L_Status` | Listing status | **Data note:** always `Active` in this export. |
| `L_Remarks` | Full listing description | FULLTEXT indexed. Embedded for semantic search (320 listings have none). |
| `L_Photos`, `PhotoCount` | Photo URLs (JSON) and count | Count shown on listing cards. |
| `LA1_UserFirstName`, `LA1_UserLastName`, `LO1_OrganizationName` | Listing agent and brokerage | Returned with search results. |
| `PoolPrivateYN`, `ViewYN`, `FireplaceYN` | Feature flags | **Data note:** stored as `'1'` for yes and `''` or NULL otherwise, not `'True'` as the handbook says. A filter on `'True'` finds nothing. Pool: 7,038 listings; view: 34,129. |
| `View`, `ArchitecturalStyle` | View description, style | Included in the embedding text (view description on 44,630 listings, style on 21,420). |
| `AssociationFee` | Monthly HOA fee | `max_hoa` filter; NULL is treated as no HOA. |
| `YearBuilt` | Year built | `min_year_built` filter. |
| `DaysOnMarket`, `CumulativeDaysOnMarket` | Days on market so far | Shown on listing cards; newest-first sort uses `DaysOnMarket`. |
| `PreviousListPrice` | Prior list price | Shows price reductions. |
| `CountyOrParish`, `ParcelNumber`, `SubdivisionName` | County, APN, community | Not used yet. |
| `ModificationTimestamp` | Last change | For incremental syncs. |

## california_sold: closed sales

Column names follow the RESO Data Dictionary; official definitions are in `docs/reso_fields.md`. All 46 columns:

| Column | Type | Usage notes |
|---|---|---|
| `ListingKey` | bigint | Listing ID. Does not match `rets_property.L_ListingID` in this export. |
| `ClosePrice` | double | Sale price. Sales under $20,000 (8 rows) are left out of statistics. |
| `CloseDate` | varchar (YYYY-MM-DD) | **Data note:** 4 rows have typo future dates (2028 to 2072); queries keep `CloseDate <= CURDATE()`. Time windows are measured back from the newest valid sale, 2026-09-17, not from today. March and September 2026 are partial months. |
| `ListPrice` | double | Asking price at contract; denominator of the list-to-close ratio. |
| `OriginalListPrice` | double | First asking price. |
| `DaysOnMarket` | bigint | DOM of the sale. 8 negative values are ignored. |
| `PurchaseContractDate` | varchar | Date the offer was accepted. |
| `ListingContractDate` | varchar | Date the listing agreement was signed. |
| `PropertyType` | varchar | **Data note:** always `Residential`. |
| `PropertySubType` | varchar | SingleFamilyResidence (74,354), Condominium (15,685), Townhouse (5,688), and others. Used to match comps by type. |
| `LivingArea` | double | Finished sq ft; denominator of $/sqft. Under 200 sq ft is ignored. |
| `LotSizeAcres`, `LotSizeSquareFeet` | double | Lot size. |
| `BedroomsTotal` | double | Bedrooms. |
| `BathroomsTotalInteger` | double | Bathrooms. |
| `MainLevelBedrooms` | double | Bedrooms on the entry level. |
| `YearBuilt` | double | Year built. |
| `Stories`, `Levels` | double, varchar | Number of floors / level description. |
| `City` | varchar | Joins to `rets_property.L_City`. No index, so per-city reads are cached in code. |
| `PostalCode` | varchar | Joins to `rets_property.L_Zip`. |
| `StateOrProvince` | varchar | State. |
| `UnparsedAddress` | varchar | Street address shown in recent-sales lists. |
| `Latitude`, `Longitude` | double | Coordinates. |
| `SubdivisionName` | varchar | Community name. |
| `HighSchool`, `MiddleOrJuniorSchool`, `HighSchoolDistrict` | varchar | Schools serving the property. |
| `ListAgentFirstName`, `ListAgentLastName`, `ListAgentFullName` | varchar | Listing agent. |
| `BuyerAgentFirstName`, `BuyerAgentLastName` | varchar | Buyer's agent. |
| `ListOfficeName`, `BuyerOfficeName` | varchar | Brokerages on each side. |
| `ViewYN`, `WaterfrontYN`, `BasementYN`, `PoolPrivateYN`, `FireplaceYN`, `AttachedGarageYN`, `NewConstructionYN` | varchar | Feature flags. |
| `GarageSpaces`, `ParkingTotal` | double | Garage and total parking spaces. |
| `AssociationFee` | double | Monthly HOA fee. |

## Where each project feature reads

| Feature | Table(s) | Key columns |
|---|---|---|
| Listing search and conversation | rets_property | L_City, L_Zip, L_SystemPrice, L_Keyword2, LM_Dec_3, LM_Int2_3, L_Type_, PoolPrivateYN, ViewYN, AssociationFee, YearBuilt |
| Market stats | california_sold + rets_property (active count) | City, PostalCode, PropertySubType, ClosePrice, ListPrice, LivingArea, DaysOnMarket, CloseDate |
| Semantic search | rets_property | L_Remarks, L_Type_, L_City, ArchitecturalStyle, View |
| Recommendations and price checks | rets_property + california_sold | listing fields above; City, LivingArea, ClosePrice, PropertySubType, CloseDate |
| Knowledge assistant (RAG) | neither directly | indexed docs; market summaries generated from california_sold |
| Weekly market report email | california_sold + rets_property (active count) | City, CloseDate, ClosePrice, ListPrice, LivingArea, DaysOnMarket, UnparsedAddress |
| New-listing alert email | rets_property | saved search filters above, DaysOnMarket (7 days or less counts as new) |
| Property summary email | rets_property + california_sold | L_Photos (first photo), L_Remarks, LA1_/LO1_ agent fields, comp check columns |
