--
-- PL/SQL script to create a Flash Array snapshot of a protection group
-- tested on Oracle 26ai and Oracle 19c
--
-- 8 December 2026
--

--
-- see guide at https://github.com/PureStorage-OpenConnect/oracle-scripts
--


CREATE OR REPLACE PROCEDURE everpure_pg_snapshot (
  p_pgroup    IN VARCHAR2,
  p_suffix    IN VARCHAR2 DEFAULT NULL,
  p_owner     IN VARCHAR2 DEFAULT 'puresnap',
  p_replicate IN VARCHAR2 DEFAULT 'N'
) AS
  c_array     VARCHAR2(200);
  c_ver       VARCHAR2(10);
  c_apitok    VARCHAR2(64);
  l_req       UTL_HTTP.req;
  l_resp      UTL_HTTP.resp;
  l_token     VARCHAR2(64);
  l_name      VARCHAR2(256);
  l_replicate VARCHAR2(64);
  l_val       VARCHAR2(1024);
  l_body      VARCHAR2(32767);
  l_buf       VARCHAR2(32767);
  l_suffix    VARCHAR2(64) := NVL(p_suffix, 'ora-' || TO_CHAR(SYSTIMESTAMP,'YYYYMMDD-HH24MISS'));
  
BEGIN
  UTL_HTTP.set_wallet('file:/u01/app/oracle/wallet');   -- auto-login wallet, no password needed

  SELECT value INTO c_array  FROM everpure_snapshot_control WHERE key = 'flash_array_url';
  SELECT value INTO c_ver    FROM everpure_snapshot_control WHERE key = 'flash_array_api_version';
  SELECT value INTO c_apitok FROM everpure_snapshot_control WHERE key = 'flash_array_api_token';
  
  IF UPPER(p_replicate) IN ('Y','TRUE') THEN
      l_replicate := chr(38)||'replicate_now=true';
  END IF;
    
  -- Step 1: login, pull x-auth-token from response headers
  l_req := UTL_HTTP.begin_request(c_array || '/api/' || c_ver || '/login', 'POST', 'HTTP/1.1');
  UTL_HTTP.set_header(l_req, 'api-token', c_apitok);
  UTL_HTTP.set_header(l_req, 'Content-Length', '0');
  l_resp := UTL_HTTP.get_response(l_req);

  FOR i IN 1 .. UTL_HTTP.get_header_count(l_resp) LOOP
    UTL_HTTP.get_header(l_resp, i, l_name, l_val);
    IF LOWER(l_name) = 'x-auth-token' THEN l_token := l_val; END IF;
  END LOOP;
  UTL_HTTP.end_response(l_resp);

  IF l_token IS NULL THEN
    RAISE_APPLICATION_ERROR(-20001, 'Login failed: no x-auth-token returned');
  END IF;

  -- Step 2: snapshot the protection group, tags created with it
  l_body := JSON_OBJECT(
              'suffix' VALUE l_suffix,
              'tags'   VALUE JSON_ARRAY(
                 JSON_OBJECT('key' VALUE 'owner',  'value' VALUE p_owner, 'copyable' VALUE TRUE),
                 JSON_OBJECT('key' VALUE 'source', 'value' VALUE 'oracle', 'copyable' VALUE TRUE)));

  l_req := UTL_HTTP.begin_request(c_array || '/api/' || c_ver || '/protection-group-snapshots?source_names=' || UTL_URL.escape(p_pgroup, TRUE) || l_replicate, 'POST', 'HTTP/1.1');
  UTL_HTTP.set_header(l_req, 'x-auth-token',   l_token);
  UTL_HTTP.set_header(l_req, 'Content-Type',   'application/json');
  UTL_HTTP.set_header(l_req, 'Content-Length', LENGTHB(l_body));
  UTL_HTTP.write_text(l_req, l_body);
  l_resp := UTL_HTTP.get_response(l_req);

  BEGIN
    LOOP
      UTL_HTTP.read_text(l_resp, l_buf, 32767);
      DBMS_OUTPUT.put_line(l_buf);
    END LOOP;
  EXCEPTION WHEN UTL_HTTP.end_of_body THEN NULL;
  END;
  UTL_HTTP.end_response(l_resp);

  IF l_resp.status_code <> 200 THEN
    RAISE_APPLICATION_ERROR(-20002, 'Snapshot failed: HTTP ' || l_resp.status_code);
  END IF;

  -- Step 3: log out so the session doesn't linger
  l_req := UTL_HTTP.begin_request(c_array || '/api/' || c_ver || '/logout', 'POST', 'HTTP/1.1');
  UTL_HTTP.set_header(l_req, 'x-auth-token', l_token);
  UTL_HTTP.set_header(l_req, 'Content-Length', '0');
  l_resp := UTL_HTTP.get_response(l_req);
  UTL_HTTP.end_response(l_resp);
END;
/