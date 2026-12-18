___

## Create Dashboard
> Creates or updates a Dashboard held in Egeria (a DataSet asset, sibling of Report). Its sheets and placements are DisplayDataContainers and DisplayDataFields.

### Display Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: The common name of an element.

>	**Alternative Labels**: "Term Name"


### Deployed Implementation Type
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The technology of the deployed resource, for example Oracle Database Server.

>	**Alternative Labels**: Deployed Impl Type


### Namespace Path
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The namespace path that qualifies the element's name within a larger naming hierarchy.


### Resource Name
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Name of a resource.


### Journal Entry
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A text entry into a journal.


### Category
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A user-defined category for the element, used to group related elements for display or search purposes.

>	**Alternative Labels**: Category Name


### Description
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A description.


### Legal
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Copyright and/or license information for the element or associated resource.


### Qualified Name
>	**Input Required**: False

>	**Attribute Type**: QN

>	**Description**: The unique, text name of an element.


### Aliases
>	**Input Required**: False

>	**Attribute Type**: Simple List

>	**Description**: Alternative names for this  field, used in different systems or contexts.

>	**Alternative Labels**: Alias


### Search Keywords
>	**Input Required**: False

>	**Attribute Type**: Simple List

>	**Description**: A list of search keywords.


### Zone Membership
>	**Input Required**: False

>	**Attribute Type**: Simple List

>	**Description**: Zones scope visibility of elements to different users.


### GUID
>	**Input Required**: False

>	**Attribute Type**: GUID

>	**Description**: A unique identifier - typically of an element in this context.

>	**Alternative Labels**: guid; Guid


### URL
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: URL for further information.


### Version Identifier
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: The version of the element

>	**Alternative Labels**: Version

>	**Default Value**: 1.0


### Refresh Time Interval
>	**Input Required**: False

>	**Attribute Type**: Simple Int

>	**Description**: How often the dashboard refreshes, in minutes (Egeria refreshTimeInterval).


### Layout Style
>	**Input Required**: False

>	**Attribute Type**: Valid Value

>	**Description**: The style of layout used to arrange the reports in a dashboard. Validated against Egeria's valid metadata values for layoutStyle.

>	**Valid Values**: grid; single-column; tabs


___
