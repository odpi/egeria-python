# Create Subscription Type commands from the Coco Data Hub workbook

Copied unchanged from `coco-workbooks/1. coco-data-hub/digital-product-subscriptions.md` in odpi/egeria-workspaces
(the file's other commands are left out).

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Carrier Transit Events

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::carrier_transit_events::transit_event

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Dangerous Goods Consignment Records

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::dangerous_goods_consignment_records::consignment_declaration
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::dangerous_goods_consignment_records::consignment_document

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::In-Transit Temperature Readings

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::in_transit_temperature_readings::temperature_reading

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Therapy Delivery Events

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::therapy_delivery_events::administration_confirmation
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::therapy_delivery_events::delivery_event

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Therapy Delivery Events

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Transport Classifications

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::transport_classifications::transport_classification

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Employee Expense Claims

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Employee Expense Claims

### Subscription Kind
PERIODIC

### Display Name
Daily refresh subscription

### Identifier
DAILY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a day.

### Subscription Notification Interval
1440

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-DAILY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each day

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Expense Approvals

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::General Ledger Balances

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Manual Journal Approvals

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Subledger Postings

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Supplier Payment Detail Changes

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::supplier_payment_detail_changes::payment_detail_change
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::supplier_payment_detail_changes::verification_evidence

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Supplier Payment Detail Changes

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Supplier Payments

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Supplier Payments

### Subscription Kind
PERIODIC

### Display Name
Daily refresh subscription

### Identifier
DAILY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a day.

### Subscription Notification Interval
1440

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-DAILY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each day

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Treatment Invoices

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Treatment Invoices

### Subscription Kind
PERIODIC

### Display Name
Daily refresh subscription

### Identifier
DAILY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a day.

### Subscription Notification Interval
1440

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-DAILY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each day

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Batch Execution Records

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::batch_execution_records::equipment_usage
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::batch_execution_records::execution_step
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::batch_execution_records::material_usage

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Batch Execution Records

### Subscription Kind
PERIODIC

### Display Name
Weekly refresh subscription

### Identifier
WEEKLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a week.

### Subscription Notification Interval
10080

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WEEKLY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each week

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Electronic Batch Records

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::electronic_batch_records::batch_record
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::electronic_batch_records::batch_record_section
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::electronic_batch_records::release_authorisation

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Equipment Qualification Status

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::equipment_qualification_status::equipment
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::equipment_qualification_status::qualification_status

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Personalised Manufacturing Schedule

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::personalised_manufacturing_schedule::manufacturing_slot
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::personalised_manufacturing_schedule::patient_material_receipt

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Personalised Manufacturing Schedule

### Subscription Kind
PERIODIC

### Display Name
Weekly refresh subscription

### Identifier
WEEKLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a week.

### Subscription Notification Interval
10080

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WEEKLY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each week

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Process Parameter Time Series

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::process_parameter_time_series::process_parameter_reading

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Process Parameter Time Series

### Subscription Kind
PERIODIC

### Display Name
Weekly refresh subscription

### Identifier
WEEKLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a week.

### Subscription Notification Interval
10080

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WEEKLY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each week

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Product Master Data

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::product_master_data::authorised_market_assignment
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::product_master_data::handling_requirement
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::product_master_data::pack_configuration
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::product_master_data::product_definition

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Product Master Data

### Subscription Kind
PERIODIC

### Display Name
Daily refresh subscription

### Identifier
DAILY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a day.

### Subscription Notification Interval
1440

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-DAILY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each day

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Product Master Data

### Subscription Kind
PERIODIC

### Display Name
Weekly refresh subscription

### Identifier
WEEKLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a week.

### Subscription Notification Interval
10080

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WEEKLY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each week

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Product Master Data

### Subscription Kind
ONE_TIME

### Display Name
Evaluation subscription

### Identifier
EVALUATION-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination just once, so that the subscriber can evaluate it.

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-ONCE-ONLY::A complete copy of the product data is delivered to the product data's destination just once

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Clinician Adverse Reaction Reports

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::clinician_adverse_reaction_reports::clinician_reaction_report

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Treatment Orders

### Subscription Kind
PERIODIC

### Display Name
Daily refresh subscription

### Identifier
DAILY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a day.

### Subscription Notification Interval
1440

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-DAILY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each day

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Access Entitlements

### Subscription Kind
PERIODIC

### Display Name
Daily refresh subscription

### Identifier
DAILY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a day.

### Subscription Notification Interval
1440

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-DAILY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each day

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Corporate Directory Entries

### Subscription Kind
PERIODIC

### Display Name
Daily refresh subscription

### Identifier
DAILY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a day.

### Subscription Notification Interval
1440

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-DAILY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each day

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Payroll Results

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Role Competency Requirements

### Subscription Kind
PERIODIC

### Display Name
Weekly refresh subscription

### Identifier
WEEKLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a week.

### Subscription Notification Interval
10080

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WEEKLY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each week

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Training Completions

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Training Completions

### Subscription Kind
PERIODIC

### Display Name
Weekly refresh subscription

### Identifier
WEEKLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a week.

### Subscription Notification Interval
10080

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WEEKLY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each week

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Worker Lifecycle Events

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Worker Master Data

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::worker_master_data::worker
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::worker_master_data::worker_assignment

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Worker Master Data

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Worker Master Data

### Subscription Kind
PERIODIC

### Display Name
Daily refresh subscription

### Identifier
DAILY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a day.

### Subscription Notification Interval
1440

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-DAILY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each day

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Worker Master Data

### Subscription Kind
PERIODIC

### Display Name
Weekly refresh subscription

### Identifier
WEEKLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a week.

### Subscription Notification Interval
10080

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WEEKLY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each week

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Worker Qualifications

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::worker_qualifications::worker_qualification

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Worker Qualifications

### Subscription Kind
PERIODIC

### Display Name
Weekly refresh subscription

### Identifier
WEEKLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a week.

### Subscription Notification Interval
10080

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-PERSONAL-DATA::Personal Information

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WEEKLY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each week

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Supplier Master Data

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::supplier_master_data::supplier
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::supplier_master_data::supplier_payment_details
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::supplier_master_data::supplier_risk_status

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Supplier Master Data

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Supplier Master Data

### Subscription Kind
PERIODIC

### Display Name
Daily refresh subscription

### Identifier
DAILY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a day.

### Subscription Notification Interval
1440

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-DAILY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each day

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Supplier Master Data

### Subscription Kind
PERIODIC

### Display Name
Weekly refresh subscription

### Identifier
WEEKLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a week.

### Subscription Notification Interval
10080

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WEEKLY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each week

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Supplier Material Certificates

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::supplier_material_certificates::certificate_of_analysis
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::supplier_material_certificates::certificate_test_result

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Third Party Onboarding Cases

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::third_party_onboarding_cases::onboarding_case
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::third_party_onboarding_cases::screening_request

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Third Party Onboarding Cases

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Batch Certification Decisions

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::batch_certification_decisions::certification_decision

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Deviations And CAPAs

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::deviations_and_capas::corrective_action
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::deviations_and_capas::deviation
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::deviations_and_capas::investigation

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Deviations And CAPAs

### Subscription Kind
PERIODIC

### Display Name
Weekly refresh subscription

### Identifier
WEEKLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a week.

### Subscription Notification Interval
10080

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WEEKLY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each week

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Laboratory Test Results

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::laboratory_test_results::certificate_of_analysis
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::laboratory_test_results::sample
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::laboratory_test_results::test_result

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Laboratory Test Results

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Laboratory Test Results

### Subscription Kind
PERIODIC

### Display Name
Weekly refresh subscription

### Identifier
WEEKLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a week.

### Subscription Notification Interval
10080

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WEEKLY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each week

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Market Authorisations

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::market_authorisations::authorisation_condition
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::market_authorisations::market_authorisation

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Occupational Exposure Bands

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::occupational_exposure_bands::band_containment_requirement
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::occupational_exposure_bands::substance_exposure_band

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Product Complaints

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::product_complaints::complaint
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::product_complaints::complaint_safety_assessment

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Goods Inventory Stock

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::goods_inventory_stock::material_issue
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::goods_inventory_stock::stock_movement
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::goods_inventory_stock::stock_position

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Goods Inventory Stock

### Subscription Kind
PERIODIC

### Display Name
Daily refresh subscription

### Identifier
DAILY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a day.

### Subscription Notification Interval
1440

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-DAILY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each day

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Goods Receipts

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::goods_receipts::goods_receipt
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::goods_receipts::receipt_inspection

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Goods Receipts

### Subscription Kind
PERIODIC

### Display Name
Hourly refresh subscription

### Identifier
HOURLY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination every hour.

### Subscription Notification Interval
60

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Goods Receipts

### Subscription Kind
PERIODIC

### Display Name
Daily refresh subscription

### Identifier
DAILY-REFRESH-SUBSCRIPTION

### Description
Delivers the product's data to the subscriber's destination once a day.

### Subscription Notification Interval
1440

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-DAILY-REFRESH::A complete refresh of the product data is delivered to the product data's destination each day

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Hazardous Material Holdings

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::hazardous_material_holdings::substance_hazard_data
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::hazardous_material_holdings::substance_holding

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___

## Create Subscription Type

### Digital Product
DigitalProduct::Coco::Material Quarantine Dispositions

### Subscription Kind
ONGOING_UPDATE

### Display Name
Ongoing update subscription

### Identifier
ONGOING-UPDATE-SUBSCRIPTION

### Description
Delivers the changes to the product's data to the subscriber's destination as they arrive in the Data Sharing Hub, at most every thirty minutes.

### Subscription Notification Interval
30

### Monitored Resources
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::material_quarantine_dispositions::quarantine_record
- PostgreSQL Relational Database::Coco PostgreSQL Server 1::coco_data_hub::material_quarantine_dispositions::release_disposition

### Subscription License Type
LicenseType::Jacquard::LICENSE-TYPE-IOU::Data for Internal Use

### Subscription Service Level Objective
ServiceLevelObjective::Jacquard::SLO-WITHIN-HOUR::Updates are delivered within 1 hour of receipt

___
