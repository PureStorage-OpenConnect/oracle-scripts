#
# Python module to connect to one or more Flash Arrays and build a dictionary
# of the arrays reachable either directly or via a fleet
#
# Graham Thornton - Sep 2026
# gthornton@everpuredata.com
#
# portions of code written by Claude/Fable
#
# requires py_pure_client
# requires python -m pip install 'setuptools<72.0.0'
#
# usage (from another script):
#
#   from fa_fleet import *
#
#   dictArgs = fReadConnectionJSON( 'arrays.json' )
#   lstArrays = fFleetArrayList( dictArgs )
#   dictFleetSorted = fFleetBuild( lstArrays, dictArgs.get( "flash_array_api_version" ) )
#   mFleetDisplay( dictFleetSorted )
#
#   for array_name, array_value in dictFleetSorted.items():
#       myArray = fFAConnect( array_name, array_value.end_point, array_value.api_token )
#       ...
#
# dictFleet is keyed on array name and holds an ntArray tuple:
#   os_name      - the OS reported by the array (may be blank or "unknown")
#   fleet_member - True if the array was discovered as part of a fleet
#   end_point    - the endpoint used to reach the array (the fleet entry point for indirect members)
#   api_token    - the api token used to reach the array
#   direct       - True if we connected to this array directly, False if only via the fleet
#

import sys
import os
import json

import warnings
warnings.filterwarnings(action='ignore')

from pypureclient import flasharray
import urllib3

from collections import namedtuple

# global variables
HALT=1
NOHALT=0
HTTP_OK=200
HTTP_FORBIDDEN=403

fleet_version = "1.2.0"

# tuple of array details
# keyed in dictFleet by array name
ntArray = namedtuple('array_name', ['os_name','fleet_member','end_point','api_token','direct'])

# dictionary to hold tuples of array details
# array_name: os_name, fleet_member, end_point, api_token, direct
dictFleet={}

# disable the HTTPS warnings
urllib3.disable_warnings()


##############################################

# GENERIC HELPERS

##############################################

#
# clean quit
#

def mQuit( message=None ):

    if( message is not None ):
        print( '============' )
        print( message )

    print( '============' )
    print( 'program terminated' )
    sys.exit( )

#
# generic error handler
#

def mError( my_halt, return_code, message ):
    print( '============' )
    print( f'error:{message}' )
    if( return_code !=0 ): print( f'return code:{return_code}' );

    # do we need to HALT execution?
    if( my_halt == HALT ): mQuit()


def fNotNone( foo, bar ):
    if foo is None: return bar
    return foo


##############################################

# JSON FILE PROCESSING

##############################################

#
# read json config file
#
def fReadConnectionJSON( myfile ):

    try:
        with open(myfile, 'r') as file:
            data = json.load(file)
            return data
    except FileNotFoundError:
        mQuit( f'Error: unable to open file: {myfile}' )

    except json.JSONDecodeError:
        mQuit( f'Error: invalid JSON format in :{myfile}' )


##############################################

# FLASH ARRAY API

##############################################

#
# extract the best available error text from a response
#

def fResponseError( response ):

    errors = getattr( response, 'errors', None )
    if errors:
        return getattr( errors[0], 'message', str( errors[0] ) )

    return getattr( response, 'reason', 'unknown error' )

#
# generic API call handler
#
# my_halt=HALT   : a non-200 status terminates the program
# my_halt=NOHALT : a non-200 status is reported and the response is returned
#                  so the caller can inspect response.status_code (e.g. 403 on a fleet member)
# an exception during the call is always reported and returns None
#

def fAPICall( fn, message, my_halt=HALT, my_verbose=False, **kwargs ):

    try:
        response = fn( **kwargs )

    except Exception as e:

        if my_verbose: mError( NOHALT, 0, f'{message}: {e}' )
        return None

    if( response.status_code != HTTP_OK ):
        if my_verbose: mError( my_halt, response.status_code, f'{message}: {fResponseError( response )}' )

    return response

#
# did the API call succeed?
#

def fAPIOK( response ):

    return response is not None and response.status_code == HTTP_OK

#
# build the context_names argument for fleet calls
# a non fleet array must not be passed context_names
#

def fContextArgs( my_fleet, my_array_name ):

    if my_fleet: return { 'context_names': [my_array_name] }
    return {}

#
# connect to the flash array
#

def fFAConnect( my_flash_array_name, my_flash_array_endpoint, my_flash_array_api_token, my_flash_array_api_version=None ):

    #print( f'connecting to Flash Array:{my_flash_array_name} API Version:{fNotNone( my_flash_array_api_version, "default" )}' )

    dict_client_args = {
        'target': my_flash_array_endpoint,
        'api_token': my_flash_array_api_token,
    }

    if( my_flash_array_api_version is not None ):
        dict_client_args['version'] = my_flash_array_api_version

    try:

        array=flasharray.Client( **dict_client_args )

    except Exception as e:

        mError( HALT, 0, f'fFAConnect failed\nmessage:{e}\nplease check Flash Array connectivity and API token' )
        return None

    response = fAPICall( array.get_arrays, 'fFAConnect failed, please check Flash Array connectivity and API token' )
    if response is None: mQuit()

    #print( ' connected' )
    return array


##############################################

# FLEET DISCOVERY

##############################################

#
# query the OS of an array (or fleet member)
# some arrays report nothing for the OS, and non fleet arrays may reject context_names
#

def fFAQueryOS( my_array, my_fleet_member, my_verbose=False ):

    os_name = "unknown"

    response = fAPICall(
        my_array.get_arrays,
        f'call to get_arrays failed for {my_fleet_member}',
        NOHALT,
        my_verbose,
        context_names=[my_fleet_member]
    )

    if not fAPIOK( response ): return os_name

    for item in response.items: os_name = fNotNone( item.os, "" )

    return os_name

#
# return the list of fleet member names for this array
# an empty list means the array is not in a fleet (or the token cannot see the fleet)
#

def fFAQueryFleetMembers( my_array, my_verbose=False ):

    response = fAPICall(
        my_array.get_fleets_members,
        'call to get_fleets_members failed',
        NOHALT,
        my_verbose
    )

    if not fAPIOK( response ): return []

    return [ item.member.name for item in response.items ]

#
# connect to the flash array and record it, and any fleet members, in dictFleet
#

def mFAQueryFleet( my_flash_array_name, my_flash_array_endpoint, my_flash_array_api_token, my_flash_array_api_version=None, my_verbose=False ):

    if my_verbose: print( f'checking fleet membership Flash Array:{my_flash_array_name}' )

    array=fFAConnect( my_flash_array_name, my_flash_array_endpoint, my_flash_array_api_token, my_flash_array_api_version )

    fleet_member_names = fFAQueryFleetMembers( array )

    if( len( fleet_member_names )==0 ):

        if my_verbose: print( f' array {my_flash_array_name} is not in a fleet' )

        my_os_name = fFAQueryOS( array, my_flash_array_name )
        dictFleet[my_flash_array_name]=ntArray( os_name=my_os_name, fleet_member=False, end_point=my_flash_array_endpoint, api_token=my_flash_array_api_token, direct=True )
        return

    if my_verbose: print( f'fleet members: {fleet_member_names}' )

    for fleet_member in fleet_member_names:

        # the array we connected to is accessed directly, everything else via the fleet
        my_direct = ( fleet_member==my_flash_array_name )

        # we might already know about this fleet member from a previous array checked
        if fleet_member in dictFleet:

            # if it was discovered via the fleet and we now have a direct connection, upgrade the record
            if my_verbose: print( f' existing:{fleet_member}' )
            if not my_direct: continue

        # check each member of the fleet to determine the OS
        # we are only interested in arrays that report Purity//FA
        # only this does not work as some arrays report nothing for the OS
        my_os_name = fFAQueryOS( array, fleet_member )
        #print( f'  {fleet_member} {my_os_name}' )

        dictFleet[fleet_member]=ntArray( os_name=my_os_name, fleet_member=True, end_point=my_flash_array_endpoint, api_token=my_flash_array_api_token, direct=my_direct )


#
# resolve the list of arrays to interrogate
# preference is the "arrays" list in the config, otherwise a single array from
# the config (flash_array_host / flash_array_api_token) or the environment (FA_HOST / API_TOKEN)
# returns a list of dictionaries with keys name, endpoint, api_token
#

def fFleetArrayList( my_dict_args ):

    lstArrays = my_dict_args.get( "arrays" )

    if( lstArrays is not None ): return lstArrays

    flash_array = my_dict_args.get( "src_flash_array_host", my_dict_args.get( "flash_array_host", os.environ.get('PUREFA_URL')))
    flash_array_api_token = my_dict_args.get( "src_flash_array_api_token", my_dict_args.get( "flash_array_api_token", os.environ.get('PUREFA_API')))

    # we got neither?
    if( flash_array is None or flash_array_api_token is None ):
        mQuit( 'flash_array_host and flash_array_api_token need to be defined in the config file or environment variables' )

    # inject this array into a list so callers can use common code for fleets and single arrays
    return [{ "name": flash_array.split(".")[0], "endpoint": flash_array, "api_token": flash_array_api_token }]


#
# walk the list of arrays, populating dictFleet, and return a copy sorted by
# fleet membership (non fleet first) and then by direct access
#

def fFleetBuild( my_lst_arrays, my_flash_array_api_version=None, my_verbose=False ):

    for cArray in my_lst_arrays:

        if my_verbose: print( '============' )
        mFAQueryFleet( cArray.get("name"), cArray.get("endpoint"), cArray.get("api_token"), my_flash_array_api_version, my_verbose )

    if( len( dictFleet )==0 ): mQuit( 'no arrays could be queried' )

    return dict(sorted( dictFleet.items(), key=lambda x: (x[1].fleet_member, not x[1].direct)))


##############################################

# FLEET DISPLAY

##############################################

#
# format one line describing an array
# column widths are taken from the supplied dictionary so lines align
#

def fFleetArrayLine( my_dict_fleet, my_array_name, my_array_value ):

    max_array_name_len=max( len(str(array_name)) for array_name in my_dict_fleet )
    max_os_name_len=max( len(str(array_value.os_name)) for array_value in my_dict_fleet.values() )

    return f'array:{my_array_name:<{max_array_name_len}} os:{my_array_value.os_name:<{max_os_name_len}} fleet:{str(my_array_value.fleet_member):<5} direct:{str(my_array_value.direct):<5} endpoint:{my_array_value.end_point} apitoken:{my_array_value.api_token}'

#
# display the fleet dictionary
#

def mFleetDisplay( my_dict_fleet ):

    print( '============' )

    if( len( my_dict_fleet )==0 ):
        print( 'fleet dictionary is empty' )
        return

    for array_name,array_value in my_dict_fleet.items():
        print( fFleetArrayLine( my_dict_fleet, array_name, array_value ) )


##############################################

# STANDALONE TEST

##############################################

if __name__ == "__main__":

    # python fa_fleet.py arrays.json
    if( len( sys.argv ) < 2 ): mQuit( 'usage: python fa_fleet.py <config.json>' )

    print( '============' )
    print( f'fa_fleet.py {fleet_version}' )

    dictArgs = fReadConnectionJSON( sys.argv[1] )
    dictFleetSorted = fFleetBuild( fFleetArrayList( dictArgs ), dictArgs.get( "flash_array_api_version" ) )
    mFleetDisplay( dictFleetSorted )
