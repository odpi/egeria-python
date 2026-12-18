___

## Link Term-Term Relationship
> Links or unlinks two glossary terms via a typed semantic relationship (e.g. Synonym, Antonym, PreferredTerm, MoreDetail).
>
>	**Alternative Names**: Term-Term Relationship; Term to Term Relationship

### Relationship Type
>	**Input Required**: True

>	**Attribute Type**: Enum

>	**Description**: The type of relationship connecting the two terms. E.g. Synonym, Antonym, PreferredTerm, ReplacementTerm, ISA. MoreDetail and FollowOn need Egeria 6.4, and the order of the terms matters. MoreDetail: Term 1 is the summary term and Term 2 goes deeper. FollowOn: Term 1 introduces the subject and Term 2 is where to learn more.

>	**Valid Values**: RelatedTerm,Synonym,Antonym,PreferredTerm,ReplacementTerm,ISA,ISARelationship,MoreDetail,FollowOn


### Term 1
>	**Input Required**: True

>	**Attribute Type**: Reference Name

>	**Description**: The name of the first term to connect.

>	**Alternative Labels**: Term; Term Name


### Term 2
>	**Input Required**: True

>	**Attribute Type**: Reference Name

>	**Description**: The name of the second term to connect.


___
