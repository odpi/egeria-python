# Asset Maker: generic asset templates (requires Egeria 6.4+)

One Create command per generic template. Attributes left out are sent as null. On an Egeria without the
template, each command stops with "needs Egeria 6.4+ (generic asset templates)" and creates nothing.

## Create Software Server Element
### Server Name
DrETest-Software-Server

### Network Address
https://server.example.com:9443

### Description
Regression test software server from the generic template.

### Version Identifier
V1.0

### Capability Name
DrETest Services


## Create Software Platform Element
### Server Name
DrETest-Software-Platform

### Network Address
https://platform.example.com:9443


## Create Data Set Element
### Display Name
DrETest Data Set

### Description
Regression test data set from the generic template.

### Formula
SELECT * FROM sales

### Formula Type
SQL


## Create Data Store Element
### Display Name
DrETest Data Store

### Resource Name
dretest-data-store

### Namespace Path
dretest

### Network Address
store.example.com:5432


## Create Relational Database Element
### Display Name
DrETest Relational Database

### Network Address
db.example.com:5432

### Secrets Store Path Name
secrets/dretest.omsecrets

### Secrets Collection Name
dretest-db


## Create Data Feed Element
### Display Name
DrETest Data Feed

### Network Address
feed.example.com:9092


## Create Data Value Element
### Display Name
DrETest Data Value

### Description
Regression test data value from the generic template.


## Create Software Component Element
### Display Name
DrETest Software Component

### Network Address
https://component.example.com:8080


## Create Deployed API Element
### Display Name
DrETest Deployed API

### Network Address
https://api.example.com/v1


## Create Analytic Model Element
### Display Name
DrETest Analytic Model

### Network Address
https://model.example.com:8080


## Create Analytic Model Run Element
### Display Name
DrETest Analytic Model Run

### Version Identifier
run-1


## Create Data File Element
### Display Name
DrETest Data File

### Resource Name
dretest-data-file.csv

### Namespace Path
dretest

### File Path Name
dretest/dretest-data-file.csv


## Create Data Folder Element
### Display Name
DrETest Data Folder

### Resource Name
dretest-data-folder

### Namespace Path
dretest

### Directory Path Name
dretest/dretest-data-folder
