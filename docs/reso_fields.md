# RESO Data Dictionary definitions for california_sold

The column names in `california_sold` follow the RESO Data Dictionary, the real estate industry's standard field
names (the same standard used by Trestle feeds). This file stands in for the Trestle metadata documentation.
Definitions are quoted from RESO Data Dictionary 2.0, https://dd.reso.org/DD2.0/Property/<FieldName>/
(long definitions are trimmed, marked [...]).

`california_sold` has 46 columns, listed here in table order.

## ListingKey

RESO definition: "A unique identifier for this record from the immediate source. This is a string that can include a Uniform Resource... [...]"

Source: https://dd.reso.org/DD2.0/Property/ListingKey/

## ViewYN

RESO definition: "The property has a view."

Source: https://dd.reso.org/DD2.0/Property/ViewYN/

## WaterfrontYN

RESO definition: "The property is on a waterfront."

Source: https://dd.reso.org/DD2.0/Property/WaterfrontYN/

## BasementYN

RESO definition: "Indicates whether or not the property has a basement."

Source: https://dd.reso.org/DD2.0/Property/BasementYN/

## PoolPrivateYN

RESO definition: "The property has a privately owned pool that is included in the sale/lease."

Source: https://dd.reso.org/DD2.0/Property/PoolPrivateYN/

## OriginalListPrice

RESO definition: "The original price of the property on the initial agreement between the seller and the seller's broker."

Source: https://dd.reso.org/DD2.0/Property/OriginalListPrice/

## CloseDate

RESO definition: "With for-sale listings, this is the date the purchase agreement was fulfilled. With lease listings, it is the date the requirements... [...]"

Source: https://dd.reso.org/DD2.0/Property/CloseDate/

## ClosePrice

RESO definition: "The amount of money paid by the purchaser to the seller for the property under the agreement."

Source: https://dd.reso.org/DD2.0/Property/ClosePrice/

## ListAgentFirstName

RESO definition: "The first name of the listing agent."

Source: https://dd.reso.org/DD2.0/Property/ListAgentFirstName/

## ListAgentLastName

RESO definition: "The last name of the listing agent."

Source: https://dd.reso.org/DD2.0/Property/ListAgentLastName/

## Latitude

RESO definition: "The geographic latitude of some reference point on the property, specified in degrees and decimal parts. Positive numbers must not include the plus symbol."

Source: https://dd.reso.org/DD2.0/Property/Latitude/

## Longitude

RESO definition: "The geographic longitude of some reference point on the property, specified in degrees and decimal parts. Positive numbers must not include the plus symbol."

Source: https://dd.reso.org/DD2.0/Property/Longitude/

## UnparsedAddress

RESO definition: "A text representation of the address with the full civic location as a single entity. It may optionally include any of City, StateOrProvince, PostalCode and Country."

Source: https://dd.reso.org/DD2.0/Property/UnparsedAddress/

## PropertyType

RESO definition: "A list of types of properties (e.g., Residential, Lease, Income, Land, Mobile, Commercial Sale)."

Source: https://dd.reso.org/DD2.0/Property/PropertyType/

## LivingArea

RESO definition: "The total livable area within the structure."

Source: https://dd.reso.org/DD2.0/Property/LivingArea/

## ListPrice

RESO definition: "The current price of the property as determined by the seller and the seller's broker. For auctions, this is the minimum or reserve price."

Source: https://dd.reso.org/DD2.0/Property/ListPrice/

## DaysOnMarket

RESO definition: "The number of days the listing is on market, as defined by the MLS business rules."

Source: https://dd.reso.org/DD2.0/Property/DaysOnMarket/

## ListOfficeName

RESO definition: "The legal name of the brokerage representing the seller."

Source: https://dd.reso.org/DD2.0/Property/ListOfficeName/

## BuyerOfficeName

RESO definition: "The legal name of the brokerage representing the buyer."

Source: https://dd.reso.org/DD2.0/Property/BuyerOfficeName/

## ListAgentFullName

RESO definition: "The first, middle and last name of the listing agent."

Source: https://dd.reso.org/DD2.0/Property/ListAgentFullName/

## BuyerAgentFirstName

RESO definition: "The first name of the buyer's agent."

Source: https://dd.reso.org/DD2.0/Property/BuyerAgentFirstName/

## BuyerAgentLastName

RESO definition: "The last name of the buyer's agent."

Source: https://dd.reso.org/DD2.0/Property/BuyerAgentLastName/

## AttachedGarageYN

RESO definition: "A flag indicating whether or not the garage is attached to the dwelling."

Source: https://dd.reso.org/DD2.0/Property/AttachedGarageYN/

## ParkingTotal

RESO definition: "The total number of parking spaces included in the sale."

Source: https://dd.reso.org/DD2.0/Property/ParkingTotal/

## PropertySubType

RESO definition: "A list of types of residential and residential lease properties (e.g., Single-Family Residence, Condominium, Townhouse) or a list... [...]"

Source: https://dd.reso.org/DD2.0/Property/PropertySubType/

## LotSizeAcres

RESO definition: "The total acres of the lot. This field is related to Lot Size Area and Lot Size Units and must be in sync with the values... [...]"

Source: https://dd.reso.org/DD2.0/Property/LotSizeAcres/

## SubdivisionName

RESO definition: "A neighborhood, community, complex or builder tract."

Source: https://dd.reso.org/DD2.0/Property/SubdivisionName/

## YearBuilt

RESO definition: "The year that an occupancy permit is first granted for the house or other local measure of initial habitability of the build... [...]"

Source: https://dd.reso.org/DD2.0/Property/YearBuilt/

## BathroomsTotalInteger

RESO definition: "The simple sum of the number of bathrooms. For example, for a property with two full bathrooms and one half bathroom... [...]"

Source: https://dd.reso.org/DD2.0/Property/BathroomsTotalInteger/

## City

RESO definition: "The city in the listing address."

Source: https://dd.reso.org/DD2.0/Property/City/

## BedroomsTotal

RESO definition: "The total number of bedrooms in the dwelling."

Source: https://dd.reso.org/DD2.0/Property/BedroomsTotal/

## PurchaseContractDate

RESO definition: "With for-sale listings, this represents the date an offer was accepted and the listing was no longer on market... [...]"

Source: https://dd.reso.org/DD2.0/Property/PurchaseContractDate/

## ListingContractDate

RESO definition: "The effective date of the agreement between the seller and the seller's broker. This is the date entered by the agent... [...]"

Source: https://dd.reso.org/DD2.0/Property/ListingContractDate/

## StateOrProvince

RESO definition: "Text field containing the accepted postal abbreviation for the state or province."

Source: https://dd.reso.org/DD2.0/Property/StateOrProvince/

## MiddleOrJuniorSchool

RESO definition: "The name of the junior or middle school having a catchment area that includes the associated property."

Source: https://dd.reso.org/DD2.0/Property/MiddleOrJuniorSchool/

## FireplaceYN

RESO definition: "Does the property include a fireplace."

Source: https://dd.reso.org/DD2.0/Property/FireplaceYN/

## Stories

RESO definition: "The number of floors in the property being sold."

Source: https://dd.reso.org/DD2.0/Property/Stories/

## HighSchool

RESO definition: "The name of the high school having a catchment area that includes the associated property."

Source: https://dd.reso.org/DD2.0/Property/HighSchool/

## Levels

RESO definition: "The number of levels in the property being sold (e.g., One, Two, Three or More, Multi/Split). A discreet horizontal plane... [...]"

Source: https://dd.reso.org/DD2.0/Property/Levels/

## MainLevelBedrooms

RESO definition: "The number of bedrooms located on the main or entry level of the property."

Source: https://dd.reso.org/DD2.0/Property/MainLevelBedrooms/

## NewConstructionYN

RESO definition: "Indicates whether or not the property is newly constructed and has not been previously occupied."

Source: https://dd.reso.org/DD2.0/Property/NewConstructionYN/

## GarageSpaces

RESO definition: "The number of spaces in the garage(s)."

Source: https://dd.reso.org/DD2.0/Property/GarageSpaces/

## HighSchoolDistrict

RESO definition: "The name of the high school district having a catchment area that includes the associated property. When only one school district is used... [...]"

Source: https://dd.reso.org/DD2.0/Property/HighSchoolDistrict/

## PostalCode

RESO definition: "The postal code portion of a street or mailing address."

Source: https://dd.reso.org/DD2.0/Property/PostalCode/

## AssociationFee

RESO definition: "A fee paid by the homeowner to the homeowner association that is used for upkeep of common areas, the neighborhood or other... [...]"

Source: https://dd.reso.org/DD2.0/Property/AssociationFee/

## LotSizeSquareFeet

RESO definition: "The total square footage of the lot. This field is related to Lot Size Area and Lot Size Units and must be in sync with the values... [...]"

Source: https://dd.reso.org/DD2.0/Property/LotSizeSquareFeet/

## CumulativeDaysOnMarket (not in california_sold)

RESO definition: "The cumulative number of days the property is on market, as defined by the MLS business rules."

rets_property has a CumulativeDaysOnMarket column; california_sold does not.

Source: https://dd.reso.org/DD2.0/Property/CumulativeDaysOnMarket/
