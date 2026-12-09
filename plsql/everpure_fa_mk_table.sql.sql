--
-- PL/SQL script to create the Puresnap Oracle control table.
--
-- 8 December 2026
--

--
-- see guide at https://github.com/PureStorage-OpenConnect/oracle-scripts
--

create table everpure_snapshot_control ( key varchar2(255), value varchar2(255) ) tablespace sysaux;

insert into everpure_snapshot_control values ('flash_array_url', 'https://myflasharray1.com' );
insert into everpure_snapshot_control values ('flash_array_api_version', '2.8' );
insert into everpure_snapshot_control values ('flash_array_api_token', 'itsasecret' );