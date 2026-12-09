--
-- PL/SQL script to create the Puresnap Oracle user.
--
-- 8 December 2026
--

--
-- see guide at https://github.com/PureStorage-OpenConnect/oracle-scripts
--

GRANT CONNECT to c##puresnap IDENTIFIED BY puresnap CONTAINER=ALL;

ALTER USER c##puresnap QUOTA 1M ON sysaux;

-- drop user c##puresnap cascade;

GRANT EXECUTE ON sys.utl_http TO c##puresnap;
GRANT EXECUTE ON sys.utl_url  TO c##puresnap; 

GRANT CREATE SESSION   TO c##puresnap;
GRANT CREATE PROCEDURE TO c##puresnap;
GRANT CREATE TABLE     TO c##puresnap; 

GRANT CREATE JOB TO c##puresnap;

BEGIN
   DBMS_NETWORK_ACL_ADMIN.APPEND_HOST_ACE(
     host => 'myflasharray.com',
     lower_port => 443, upper_port => 443,
     ace  => xs$ace_type(privilege_list => xs$name_list('http'),
                         principal_name => 'c##puresnap',
                         principal_type => xs_acl.ptype_db));
END;
/
