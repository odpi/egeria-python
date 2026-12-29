___

## Classify Governance Measurements
> Classify an existing element with the Governance Measurements classification (0450), recording actual governance measurement values.

### Target Element
>	**Input Required**: True

>	**Attribute Type**: Reference Name

>	**Description**: Qualified name of the existing element being classified or linked.


### Data Collection Start Time
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Start time for the data collection period.


### Data Collection End Time
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: End time for the data collection period.


### Governance Measurements Counts
>	**Input Required**: False

>	**Attribute Type**: Dictionary

>	**Description**: Map of measurement name to whole number, for example "actualRecords: 90" (0450 GovernanceMeasurements classification).

>	| Parameter Name | Parameter Value |
>	|---|---|
>	| example_key | example_value |


### Governance Measurements Values
>	**Input Required**: False

>	**Attribute Type**: Dictionary

>	**Description**: Map of measurement name to text value (0450 GovernanceMeasurements classification).

>	**Alternative Labels**: Governance Measurements

>	| Parameter Name | Parameter Value |
>	|---|---|
>	| example_key | example_value |


### Governance Measurements Flags
>	**Input Required**: False

>	**Attribute Type**: Dictionary

>	**Description**: Map of measurement name to true or false (0450 GovernanceMeasurements classification).

>	| Parameter Name | Parameter Value |
>	|---|---|
>	| example_key | example_value |


### Governance Measurements Dates
>	**Input Required**: False

>	**Attribute Type**: Dictionary

>	**Description**: Map of measurement name to ISO date, for example "lastRun: 2027-01-31T00:00:00Z" (0450 GovernanceMeasurements classification).

>	| Parameter Name | Parameter Value |
>	|---|---|
>	| example_key | example_value |


### Journal Entry
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A text entry into a journal.


### Effective From
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The beginning of when an element is viewable.


### Effective Time
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The time at which an element must be effective in order to be returned by the request.


### Effective To
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The ending time at which an element is visible.


### External Source GUID
>	**Input Required**: False

>	**Attribute Type**: GUID

>	**Description**: The unique identifier of an external source.


### External Source Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The name of an external source


### For Duplicate Processing
>	**Input Required**: False

>	**Attribute Type**: Bool

>	**Description**: Flag indicating if the request is to support duplicate processing.


### For Lineage
>	**Input Required**: False

>	**Attribute Type**: Bool

>	**Description**: Flag indicating if the request is to support lineage.


### Request ID
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A user provided or system generated request id for a conversation.


___
