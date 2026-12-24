___

## Setup Valid Metadata Value
> Create or update the valid value for a particular open metadata property name.

### Metadata Property Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: The open metadata property name the valid value is set up for.


### Type Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The open metadata type name the valid value applies to; leave unset to apply to all types.


### Preferred Value
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The preferred value -- the value itself, as stored and exchanged. For Setup/Clear Valid Metadata commands, the value being set up for the property (or map name/value); required there unless a Metadata Value Table is given.


### Metadata Display Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Display name for the valid metadata value.


### Metadata Description
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Description of the valid metadata value.


### Journal Entry
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A text entry into a journal.


### Metadata Value Table
>	**Input Required**: False

>	**Attribute Type**: Table

>	**Description**: Several values to set up for the same property in one command, as a markdown table with a header row. Columns: Preferred Value (required), Display Name, Description. Use instead of the single Preferred Value.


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


### Only Add Missing
>	**Input Required**: False

>	**Attribute Type**: Bool

>	**Description**: If true, a value that is already set up is left exactly as it is, whatever its status, and only missing values are added. If false or not given, a value that is already set up is replaced by what this command says.

>	**Default Value**: false


___
