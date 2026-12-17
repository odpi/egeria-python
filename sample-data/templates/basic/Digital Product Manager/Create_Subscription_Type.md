___

## Create Subscription Type
> Add a way to subscribe to a digital product: one-time, periodic or ongoing-update. A subscription type is not an Egeria type: Egeria creates the product's notification type and returns the governance action process that Initiate Subscription runs to set up a subscription. Safe to re-run: an existing subscription type with the same Identifier isn't duplicated. Its interval is updated and missing monitored resources are added; its name, description and service level stay as they were.

### Digital Product
>	**Input Required**: True

>	**Attribute Type**: Reference Name

>	**Description**: The digital product the subscription type is added to (name, qualified name or GUID).


### Subscription Kind
>	**Input Required**: True

>	**Attribute Type**: Valid Value

>	**Description**: How often subscribers are notified, and so how often the product's data is delivered: ONE_TIME (a single delivery, typically to evaluate the product), PERIODIC (every Minimum Notification Interval minutes) or ONGOING_UPDATE (when a Monitored Resource changes, but no more often than every Minimum Notification Interval minutes).

>	**Valid Values**: ONE_TIME,PERIODIC,ONGOING_UPDATE

>	**Default Value**: ONE_TIME


### Display Name
>	**Input Required**: True

>	**Attribute Type**: Simple

>	**Description**: The common name of an element.

>	**Alternative Labels**: "Term Name"


### Journal Entry
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A text entry into a journal.


### Description
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A description.


### Category
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: A user specified category name that can be used for example, to define product types or agreement types.

>	**Alternative Labels**: Category Name


### Qualified Name
>	**Input Required**: False

>	**Attribute Type**: QN

>	**Description**: A unique qualified name for the element. Generated using the qualified name pattern  if not user specified.


### Minimum Notification Interval
>	**Input Required**: False

>	**Attribute Type**: Simple Int

>	**Description**: Minimum minutes between notifications. For a Notification Type with no monitored resources it is the period between notifications; with monitored resources it throttles how often notifications are sent. For a Subscription Type it is the delivery interval of a PERIODIC subscription and the minimum interval of an ONGOING_UPDATE one. In MINUTES.

>	**Alternative Labels**: Subscription Notification Interval


### Monitored Resources
>	**Input Required**: False

>	**Attribute Type**: Reference Name List

>	**Description**: For an ONGOING_UPDATE subscription: the elements whose changes trigger a notification -- typically the product's asset.


### Version Identifier
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Published product version identifier.

>	**Alternative Labels**: Version

>	**Default Value**: 1.0


### GUID
>	**Input Required**: False

>	**Attribute Type**: GUID

>	**Description**: A system generated unique identifier.

>	**Alternative Labels**: Guid; guid


### URL
>	**Input Required**: False

>	**Attribute Type**: Simple

>	**Description**: Link to supporting information


### Search Keywords
>	**Input Required**: False

>	**Attribute Type**: Simple List

>	**Description**: Keywords to facilitate finding the element


___
