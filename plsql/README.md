
# Everpure Storage OpenConnect Oracle PL/SQL Scripts 

# Technical Requirements
All scripts in this repository are designed for Oracle 26ai and Oracle 19c.\
Most of these scripts will probably also work on Oracle 23, Oracle 18 and Oracle 12.

# Requirements

- Oracle 26ai or Oracle 19c
- Purity 6.x or later
- Database files on Everpure Flash Storage

# Files

- everpure_fa_pg_snap.sql - PL/SQL code block to call a snapshot using the Purity REST API
- everpure_fa_mk_user.sql - script to create the puresnap user (example is 26ai).
- everpure_fa_mk_table.sql - script to create the everpure_snapshot_control table - needed by everpure_fa_pg_snap.sql

# Blog Post

A blog post that covers the implementation of the PL/SQL package is shown here:\
https://gruffdba.com/2026/12/08/making-an-oracle-database-storage-snapshot-on-everpure-flash-array-using-just-pl-sql/
