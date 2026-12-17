# Real estate data glossary

Terms used by the IDX assistant and in the MLS tables, with how each one is calculated in this project.

## Days on market (DOM)

DOM, short for days on market, is the number of days a property was listed for sale before it went under contract
(an accepted offer). A low DOM means homes sell quickly, which usually signals strong demand. In `california_sold`,
`DaysOnMarket` is the DOM of each sale; in `rets_property` it is how long an active listing has been on the market
so far. The assistant reports the median DOM for an area because a few listings that sat for a year would distort
an average. Negative DOM values are data-entry errors and are ignored.

## Cumulative days on market (CDOM)

CDOM counts the total days a property has been on the market across relistings. If a home is withdrawn and listed
again, DOM restarts but CDOM keeps counting. `rets_property` has a `CumulativeDaysOnMarket` column;
`california_sold` does not.

## List-to-close ratio (sale-to-list ratio)

The list-to-close ratio compares what a home sold for with its asking price:
list-to-close ratio = ClosePrice / ListPrice x 100.
100% means it sold exactly at asking; above 100% means buyers paid more than asking (common in competitive
markets); below 100% means buyers negotiated the price down. It is a quick read on negotiation leverage. The
assistant averages it over an area's sales and also reports the share of homes that sold over asking. Ratios
below 50% or above 200% are treated as data-entry errors and left out.

## Original list price vs. list price

`OriginalListPrice` is the price when the home was first listed. `ListPrice` is the asking price at the time of
the contract, after any price cuts. Comparing them shows whether a seller had to reduce the price.

## Close price and close date

`ClosePrice` is the final amount the buyer paid. `CloseDate` is when the sale was completed (escrow closed).
The sold data in this project covers March 18 to September 17, 2026.

## Median price

The middle sale price when all prices are sorted. Half the homes sold for more and half for less. The median is
preferred over the average for home prices because a few very expensive sales pull the average up.

## Price per square foot ($/sqft)

Close price divided by living area (finished square feet). It lets homes of different sizes be compared. Smaller
homes usually have a higher price per square foot than larger homes in the same area. Living areas under 200 sq ft
are treated as errors and left out.

## Comparable sales (comps)

Recent sales of similar homes nearby, used to judge whether a listing's price is reasonable. In this project a
listing's comps are sales in the same city within the last 6 months of data, with living area within 20% of the
listing (and the same property type when at least 3 such sales exist). The comp price is the median sold price
per square foot times the listing's square footage. A list price within 5% of the comp price is in line with
comps; more than 5% above or below is reported as above or below comps.

## Months of inventory

How long the current supply of homes would last at the current pace of sales:
months of inventory = active listings / homes sold per month.
Under 3 months is a seller's market, 3 to 6 months is balanced, and over 6 months is a buyer's market.

## Seller's market, buyer's market, balanced market

In a seller's market demand outpaces supply: homes sell fast, often at or above asking, and buyers face
competition. In a buyer's market there is more supply than demand: homes sit longer and buyers can negotiate.
A balanced market favors neither side.

## Active, pending, closed, withdrawn, expired

Listing statuses. Active means for sale. Pending (under contract) means an offer was accepted but the sale has not
closed. Closed means sold. Withdrawn means the seller took it off the market; expired means the listing agreement
ended without a sale. Every row in this project's `rets_property` export is Active.

## Escrow

The period between an accepted offer and closing, when a neutral third party holds the buyer's deposit and
documents while inspections, the appraisal and financing are completed. In California escrow commonly lasts
about 30 to 45 days.

## Contingency

A condition in a purchase contract that must be met for the sale to go through, such as an inspection,
appraisal, or loan contingency. Buyers can cancel without losing their deposit if a contingency is not met.

## Appraisal

A licensed appraiser's estimate of a home's market value, usually required by the buyer's lender. If the
appraisal comes in below the price, the buyer may need to renegotiate or pay the difference.

## HOA and association fee

A homeowners association (HOA) maintains shared areas in condo complexes and planned communities.
`AssociationFee` is the monthly HOA fee in dollars. A missing fee usually means there is no HOA.

## MLS, IDX and RESO

An MLS (multiple listing service) is the database real estate agents use to share listings. IDX (Internet Data
Exchange) is the set of rules that lets brokers show other brokers' MLS listings on their websites. RESO (Real
Estate Standards Organization) publishes the Data Dictionary, the standard field names such as `ClosePrice` and
`DaysOnMarket` that most MLS data, including Trestle feeds, follows.

## APN (parcel number)

The assessor's parcel number, a unique ID the county assigns to each piece of land. Stored in
`rets_property.ParcelNumber`.

## Cap rate

For income properties, the capitalization rate is net operating income (yearly rent minus operating expenses,
before the mortgage) divided by the property's price. A $1,000,000 building earning $50,000 a year net has a
5% cap rate. Higher cap rates mean more income per dollar, usually with more risk.

## New construction

A home that is newly built and has not been lived in before (`NewConstructionYN`).

## Lot size

The land area of the property, in square feet (`LotSizeSquareFeet`) or acres (`LotSizeAcres`). One acre is
43,560 square feet.
