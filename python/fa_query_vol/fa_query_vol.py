#
# Python script to query FA to determine the name of a volume based on the SCSI ID, Volume ID or volume name
#
# Graham Thornton - Sep 2026
# gthornton@everpuredata.com
#
# portions of code written by Claude/Fable
#
# requires py_pure_client
# requires python -m pip install 'setuptools<72.0.0'
# requires fa_fleet.py in the same directory (or on PYTHONPATH)
#
# usage:
# python fa_query_vol.py -f json/arrays.json -l gct-oradb-lvm-src00,gct-oradb-lvm-src01,gct-oradb-lvm-src02,gct-oradb-lvm-src03 -t n -z
#

import os
import re
import datetime
import argparse

from collections import namedtuple

# fleet connection, API helpers and error handling live in fa_fleet
from fa_fleet import HALT, NOHALT, HTTP_OK, HTTP_FORBIDDEN
from fa_fleet import mQuit, mError, fNotNone, fReadConnectionJSON
from fa_fleet import fAPICall, fAPIOK, fContextArgs, fFAConnect
from fa_fleet import fFleetArrayList, fFleetBuild, fFleetArrayLine, mFleetDisplay

version = "1.2.0"

# Constants
DEFAULT_SERIAL_PREFIX = "624a9370"
DEFAULT_SERIAL_PREFIX = "3624a9370"
SERIAL_LENGTH_FULL = 32
SERIAL_LENGTH_PURE = 24
NOT_FOUND = "not_found"
DEFAULT_KEY = "#default"
NOT_APPLICABLE = "N/A"

verbose=False

# tuple of volume details
# keyed in dictVolumes by volume_key + "#" + array_name (or "#default" when not yet found)
ntVolume = namedtuple('t_volume_key', ['t_volume_name', 't_array', 't_serial_id', 't_original_serial_id', 't_protection_groups'])

# dictionary to hold tuples of volume details that are found
dictVolumes = {}

# dictionary to hold the execution arguments
dictArgs={}


##############################################

# VOLUME QUERIES

##############################################

#
# Normalize whatever the user (or the OS) gives us into the 24-char hex
# serial that FlashArray reports in the volume `serial` field.
#
# this function written by Claude
#
# Accepts forms such as:
#   naa.624a9370513519106e354b37000110ce     (SCSI device id, 32 hex)
#   624a9370513519106e354b37000110ce         (same, no prefix)
#   eui.00...                                (NVMe id)
#   513519106E354B37000110CE                 (already the Pure serial)
#

def fNormalizeSerial(raw):

    s = raw.strip().lower()
    s = re.sub(r"^(naa\.|eui\.|0x)", "", s)
    s = re.sub(r"[^0-9a-f]", "", s)          # strip any stray separators

    # A full SCSI WWN for Pure is 32 hex chars beginning with the OUI 624a9370.
    # The Pure volume serial is the trailing 24 chars.
    if len(s) == SERIAL_LENGTH_FULL and s.startswith(DEFAULT_SERIAL_PREFIX):
        s = s[8:]
    elif len(s) > SERIAL_LENGTH_PURE:                         # e.g. NVMe EUI with leading pad
        s = s[-SERIAL_LENGTH_PURE:]

    return s.upper()


#
# return the list of protection group names a volume belongs to
#

def fFAQueryProtectionGroups( my_array, my_array_name, my_fleet, my_volume_name, my_verbose=False ):

    my_protection_groups = []

    response = fAPICall(
        my_array.get_volumes_protection_groups,
        f'call to get_volumes_protection_groups failed for {my_volume_name}',
        NOHALT,
        my_verbose,
        member_names=[my_volume_name],
        **fContextArgs( my_fleet, my_array_name )
    )

    if not fAPIOK( response ): return my_protection_groups

    for item in response.items: my_protection_groups.append( item.group.name )

    return my_protection_groups


#
# record a found volume in dictVolumes
# the placeholder "#default" entry (if present) is removed and replaced with
# an entry keyed on the array the volume was found on
#

def mRecordVolume( my_nt_key, my_new_nt_key, my_volume_name, my_array_name, my_serial_id, my_original_serial_id, my_protection_groups ):

    if my_nt_key in dictVolumes:
        dictVolumes.pop( my_nt_key )

    dictVolumes[my_new_nt_key] = ntVolume(
        t_volume_name=my_volume_name,
        t_array=my_array_name,
        t_serial_id=my_serial_id,
        t_original_serial_id=my_original_serial_id,
        t_protection_groups=my_protection_groups
    )


#
# find the volume based on volume-name or serial id
# my_key_name might be a volume name, a serial id
# my key type is N, S or F
# returns the http status code of the query
#

# my_array is the handle to the Flash Array
# my_array_name is a string with the name of the Flash Array
# my_fleet True or False - is this a fleet enable FA?
# my_nt is the named tuple
# my_nt_key is the named tuple key (e.g. VolumeName#default or SN#default )
# my_key_type determines what we are looking for - N, S or F


def fFAQueryVolume( my_array, my_array_name, my_fleet, my_nt, my_nt_key, my_key_type="N", my_verbose=False ):

    # common arguments for every volume query
    vol_params = {
        'destroyed': False,
        'allow_errors': True,
    }
    vol_params.update( fContextArgs( my_fleet, my_array_name ) )

    # Define subfunctions inside the main function

    # query volume by exact name
    def fFAQueryVolumeName( my_nt_key ):

        my_volume_name = my_nt.t_volume_name

        if my_verbose: print( f'  checking for volume name:{my_volume_name} on array {my_array_name}' )

        response = fAPICall(
            my_array.get_volumes,
            f'call to get_volumes failed on {my_array_name}',
            NOHALT,
            my_verbose,
            names=[my_volume_name],
            **vol_params
        )

        if not fAPIOK( response ): return response

        for item in response.items:
            print( f'  volume found on {my_array_name}' )

            my_protection_groups = fFAQueryProtectionGroups( my_array, my_array_name, my_fleet, my_volume_name )

            mRecordVolume( my_nt_key, my_volume_name+"#"+my_array_name, my_volume_name, my_array_name, item.serial, NOT_APPLICABLE, my_protection_groups )

        return response

    # query volume by partial name match
    def fFAQueryVolumeFuzzy( my_nt_key ):

        if my_verbose: print( f'  checking for fuzzy volume name:{my_nt.t_volume_name} on array {my_array_name}' )

        response = fAPICall(
            my_array.get_volumes,
            f'call to get_volumes failed on {my_array_name}',
            NOHALT,
            my_verbose,
            **vol_params
        )

        if not fAPIOK( response ): return response

        for item in response.items:

            if my_nt.t_volume_name not in item.name: continue

            print( f'  volume {item.name} found on {my_array_name}' )

            my_protection_groups = fFAQueryProtectionGroups( my_array, my_array_name, my_fleet, item.name )

            mRecordVolume( my_nt_key, item.name+"#"+my_array_name, item.name, my_array_name, item.serial, NOT_APPLICABLE, my_protection_groups )

        return response

    # query volume by serial ID
    def fFAQueryVolumeSerial( my_nt_key ):

        my_original_serial_id = my_nt.t_serial_id
        my_serial_id = fNormalizeSerial( my_original_serial_id )

        if my_verbose: print( f'  checking for serial id:{my_serial_id} on array {my_array_name}' )

        # only report the original serial when normalisation changed it
        if ( my_serial_id == my_original_serial_id ):
            my_original_serial_id=NOT_APPLICABLE

        my_filter='serial=\''+my_serial_id+'\''

        response = fAPICall(
            my_array.get_volumes,
            f'call to get_volumes failed on {my_array_name}',
            NOHALT,
            my_verbose,
            filter=my_filter,
            **vol_params
        )

        if not fAPIOK( response ): return response

        for item in response.items:
            print( f'  volume found on {my_array_name}' )

            my_protection_groups = fFAQueryProtectionGroups( my_array, my_array_name, my_fleet, item.name )

            mRecordVolume( my_nt_key, my_serial_id+"#"+my_array_name, item.name, my_array_name, my_serial_id, my_original_serial_id, my_protection_groups )

        return response

    # main dispatcher logic
    if my_key_type=='N':
        response = fFAQueryVolumeName( my_nt_key )
    elif my_key_type=='F':
        response = fFAQueryVolumeFuzzy( my_nt_key )
    elif my_key_type=='S':
        response = fFAQueryVolumeSerial( my_nt_key )
    else:
        mError( NOHALT, 0, f'unknown query type {my_key_type}' )
        return None

    # the call itself failed (exception) - nothing to inspect
    if response is None: return None

    if response.status_code == HTTP_FORBIDDEN:
        print( f'  NOTE: API token does not have required privileges for fleet operations on {my_array_name}' )

    return response.status_code


##############################################

# VOLUME LIST PROCESSING

##############################################

#
# build the placeholder tuple for a volume key based on the list type
# N or F : the key is a volume name
# S      : the key is a serial id
#

def fMakeVolumeTuple( my_volume_key, my_list_type ):

    volume_name = NOT_FOUND
    serial_id = NOT_FOUND

    if( my_list_type in ( "N", "F" ) ): volume_name = my_volume_key
    if( my_list_type == "S" ): serial_id = my_volume_key

    return ntVolume( t_volume_name=volume_name, t_array=NOT_FOUND, t_serial_id=serial_id, t_original_serial_id=NOT_APPLICABLE, t_protection_groups=[] )


#
# report the volumes found, optionally filtered on array name
# returns the comma separated list of serial ids found
#

def fReportVolumes( my_array_filter ):

    print( '============' )

    if( len( dictVolumes )==0 ):
        print( 'no volumes found' )
        print( '============' )
        print( f'common protection groups:[]' )
        return ""

    serial_list=""
    sep=""

    # determine the width of the columns
    max_volume_name_len=max( len(str(value.t_volume_name)) for value in dictVolumes.values() )
    max_array_name_len=max( len(str(value.t_array)) for value in dictVolumes.values() )

    common_array=NOT_FOUND
    common_pg=[NOT_FOUND]

    # for every volume found
    for key, value in dictVolumes.items():

        # if we are filtering on array
        if( my_array_filter is not None and value.t_array != my_array_filter ): continue

        # if this is the first entry considered set the common array and protection groups
        if common_array==NOT_FOUND: common_array=value.t_array
        if common_pg==[NOT_FOUND]: common_pg=value.t_protection_groups

        # the common pg is the intersection of the last value and the new value
        common_pg=list( set( common_pg ) & set( value.t_protection_groups ))

        # if volumes do not all live on the same array there cannot be a single PG
        if common_array != value.t_array: common_pg=[]

        str_original_serial_id=""
        if value.t_original_serial_id != NOT_APPLICABLE: str_original_serial_id=" original_serial_id:"+value.t_original_serial_id

        print( f'name:{value.t_volume_name:<{max_volume_name_len}} serial_id:{value.t_serial_id:<{SERIAL_LENGTH_PURE}} array:{value.t_array:<{max_array_name_len}}{str_original_serial_id}' )

        # add this to the serial id list for reporting later
        if( value.t_serial_id != NOT_FOUND ):
            serial_list=serial_list+sep+value.t_serial_id
            sep=","

    print( '============' )
    print( f'common protection groups:{common_pg}' )

    return serial_list


#
# write the mpio user_friendly_names map to stdout and optionally to a file
# my_mpio_map is "YES" for stdout only, otherwise the name of the file to write
#

def mWriteMPIOMap( my_mpio_map ):

    print( '============' )

    lst_lines=[ 'multipaths {' ]

    for key, value in dictVolumes.items():

        # a volume that was not found has no wwid to map
        if( value.t_array == NOT_FOUND ): continue

        lst_lines.append( '        multipath {' )
        lst_lines.append( f'                wwid                    {value.t_original_serial_id}' )
        lst_lines.append( f'                alias                   {value.t_volume_name}' )
        lst_lines.append( '        }' )

    lst_lines.append( '}' )

    for line in lst_lines: print( line )

    if( my_mpio_map == "YES" ): return

    try:

        with open( my_mpio_map, "w" ) as f:

            print( f'writing mpio map to {my_mpio_map}' )
            for line in lst_lines: f.write( line+'\n' )

    except OSError as e:
        mError( NOHALT, 0, f'unable to write to {my_mpio_map}: {e}' )


##############################################

# MAIN BLOCK

##############################################

def doMain( ):

    # parse the command line args
    parser = argparse.ArgumentParser(
                    prog='fa_query_vol ', usage='%(prog)s [ options ]',
                    description='query a volume on an Everpure Flash Array or fleet',
                    epilog='coded by Graham Thornton - gthornton@everpuredata.com')

    parser.add_argument('-a','--array_name', help='array name filter', required=False)
    parser.add_argument('-l','--volume_list', help='volume list', required=True)
    parser.add_argument('-t','--list_type', help='list type: n-volume name, s-serial, f-fuzzy name (default is n)', required=False)
    parser.add_argument('-z','--serial_list', action='store_true', help='return a list of serial ids(default no)', required=False)
    parser.add_argument('-j','--config_file', help='json document of config options', required=False)

    parser.add_argument( '-m','--mpio_map', nargs='?', const='YES', default='NO', help='create mpio user_friendly_names map (default no)')

    args = parser.parse_args()


    print( '============' )
    print( f'fa_query_vol.py {version} started at {datetime.datetime.now()}' )


    #
    # sanity check
    #
    lst_volume_keys=args.volume_list.split( ',' )
    list_type=fNotNone( args.list_type, "N" ).upper()
    if list_type not in ['N','S','F']: mQuit( 'list type must be (N)ame, (S)erial or (F)uzzy' )


    #
    # read the config file
    #
    global dictArgs
    if( args.config_file is not None ): dictArgs = fReadConnectionJSON( args.config_file )
    elif not os.environ.get('PUREFA_URL'):
        mQuit( 'No config file provided and PUREFA_URL environment variable not set' )


    #
    # build the fleet dictionary from the arrays in the config (or environment)
    # arrays are sorted by fleet membership (non fleet first) and then by direct access
    #
    flash_array_api_version = dictArgs.get( "flash_array_api_version" )
    lstArrays = fFleetArrayList( dictArgs )
    dictFleetSorted = fFleetBuild( lstArrays, flash_array_api_version, verbose )


    #
    # if this is not a fuzzy match, pre-populate the dictVolumes
    # with a "not found" entry.  these get replaced if volumes are found
    # we do not do this if the match is fuzzy
    #
    if( list_type != "F" ):

        for volume_key in lst_volume_keys:

            # assume the volume does not exist
            # volume may exist on more than one array so the key is compounded
            # volume_name + "#default"
            dictVolumes[volume_key+DEFAULT_KEY] = fMakeVolumeTuple( volume_key, list_type )


    #
    # summarise the arrays we found
    #
    mFleetDisplay( dictFleetSorted )


    #
    # for every array we found earlier....
    #
    fuzzy=""
    if( list_type == "F" ): fuzzy=" - fuzzy match"

    for array_name,array_value in dictFleetSorted.items():

        print( '============' )
        if verbose: print( fFleetArrayLine( dictFleetSorted, array_name, array_value ) )

        myArray = fFAConnect( array_name, array_value.end_point, array_value.api_token, flash_array_api_version )

        #
        # enumerate the volume list to determine if the volumes exist
        # entries may be volume names or volume serial IDs
        # depending on the value of list_type (N, S or F)
        #
        for volume_key in lst_volume_keys:

            #print( f' searching for {volume_key}{fuzzy}' )

            my_tuple = fMakeVolumeTuple( volume_key, list_type )

            status_code = fFAQueryVolume( myArray, array_name, array_value.fleet_member, my_tuple, volume_key+DEFAULT_KEY, list_type, True )

            # a 403 means the token cannot see this fleet member - no point trying the remaining volumes
            if( status_code == HTTP_FORBIDDEN ): break


    #
    # report what we found
    #
    serial_list = fReportVolumes( args.array_name )


    #
    # do we want a list of serial ids?
    #
    if( args.serial_list ):
        print( '============' )
        print( f'serial id list:{serial_list}' )


    #
    # do we want an mpio friendly names map?
    #
    if( args.mpio_map != "NO" ):

        if( list_type != "S" ): print( 'MPIO map generation requires searching by serial ID' )
        else: mWriteMPIOMap( args.mpio_map )


    #
    # end of program
    #
    print( '============' )
    print( 'complete' )


if __name__ == "__main__": doMain()
