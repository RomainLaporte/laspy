import json
import os
import subprocess
from pathlib import Path
from typing import Dict

import pytest

import laspy
from laspy.vlrs.geotiff import (
    GeographicTypeGeoKey,
    ProjectedCSTypeGeoKey,
    VerticalCSTypeGeoKey,
    VerticalUnitsGeoKey,
)
from laspy.vlrs.known import GeoKeyDirectoryVlr
from tests.test_common import autzen_geo_proj_las, autzen_las, test1_4_las

try:
    import pyproj
except ModuleNotFoundError:
    pyproj = None


@pytest.fixture()
def file_wkt():
    return laspy.read(test1_4_las)


@pytest.fixture()
def file_geotiff():
    return laspy.read(autzen_las)


@pytest.fixture()
def file_geotiff_geo_proj():
    return laspy.read(autzen_geo_proj_las)


@pytest.fixture()
def file_with_both_wkt_and_geotiff_vlrs():
    path = Path(__file__).parent / "data" / "file_with_both_wkt_and_geotiff_vlrs.las"
    return laspy.read(path)


def has_pyproj() -> bool:
    return pyproj is not None


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_parse_crs_wkt(file_wkt):
    assert "Bound CRS" in file_wkt.header.parse_crs().type_name


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_parse_crs_geotiff(file_geotiff, file_geotiff_geo_proj):
    assert "Projected CRS" in file_geotiff.header.parse_crs().type_name
    assert (
        file_geotiff.header.parse_crs().to_epsg()
        == file_geotiff_geo_proj.header.parse_crs().to_epsg()
        == 2994
    )

    geokeys1 = get_geokeys(file_geotiff.header)
    geokeys2 = get_geokeys(file_geotiff_geo_proj.header)

    assert (
        geokeys1[ProjectedCSTypeGeoKey.id] == geokeys2[ProjectedCSTypeGeoKey.id] == 2994
    )
    assert GeographicTypeGeoKey.id not in geokeys1
    assert geokeys2[GeographicTypeGeoKey.id] == 4152


def get_geokeys(header: laspy.LasHeader) -> Dict:
    geo_vlr = header.vlrs.get_by_id("LASF_Projection")
    for rec in geo_vlr:
        if isinstance(rec, GeoKeyDirectoryVlr):
            return {k.id: k.value_offset for k in rec.geo_keys}

    return {}


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_add_crs_wkt():
    header = laspy.LasHeader(point_format=6, version="1.4")
    crs = pyproj.CRS.from_epsg(6432)
    header.add_crs(crs)

    lasf_proj = header.vlrs.get_by_id("LASF_Projection")

    assert len(lasf_proj) > 0
    assert hasattr(lasf_proj[0], "string")
    assert lasf_proj[0].string == crs.to_wkt()
    assert header.global_encoding.wkt


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_handle_empty_crs_wkt_string():
    header = laspy.LasHeader(point_format=6, version="1.4")
    empty_wkt_crs = laspy.vlrs.known.WktCoordinateSystemVlr(wkt_string="")
    header.vlrs.append(empty_wkt_crs)

    crs = header.parse_crs()
    assert crs is None


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_add_crs_geotiff():
    """
    Test adding geotiff crs seems ok
    """
    header = laspy.LasHeader(point_format=3, version="1.2")
    crs = pyproj.CRS.from_epsg(6432)
    header.add_crs(crs)

    lasf_proj = header.vlrs.get_by_id("LASF_Projection")

    assert len(lasf_proj) > 0
    assert hasattr(lasf_proj[0], "geo_keys")
    assert hasattr(lasf_proj[1], "strings")
    assert header.global_encoding.wkt == False

    las = laspy.LasData(header=header)
    las = laspy.lib.write_then_read_again(las)
    epsg = las.header.parse_crs().to_epsg()
    assert epsg == 6432, "epsg after read-write is not the same"


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_add_crs_compatibility():
    header = laspy.LasHeader(point_format=3, version="1.4")
    crs = pyproj.CRS.from_epsg(6432)
    header.add_crs(crs, keep_compatibility=False)

    lasf_proj = header.vlrs.get_by_id("LASF_Projection")

    assert len(lasf_proj) > 0
    assert hasattr(lasf_proj[0], "string")
    assert lasf_proj[0].string == crs.to_wkt()
    assert header.global_encoding.wkt


def has_pdal():
    try:
        subprocess.run(["pdal", "--version"], capture_output=True, check=True)
    except:
        return False
    else:
        return True


def get_pdal_srs(filename):
    process = subprocess.run(
        ["pdal", "info", "--metadata", filename], capture_output=True, check=True
    )
    json_output = json.loads(process.stdout.decode("utf-8"))["metadata"]["srs"]
    return json_output["wkt"], json_output["proj4"]


def geotiff_crs_pdal_test(crs):
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.add_crs(crs)

    tmp_filename = f"delete_me_pdal_test_cs_{crs.to_epsg()}.las"

    las = laspy.LasData(header=header)
    las.write(tmp_filename)

    try:
        pdal_wkt, _ = get_pdal_srs(tmp_filename)

    finally:
        os.remove(tmp_filename)

    # We don't use pdal's proj4 as its seems not complete enough
    # to be 100% equal, while the wkt seems ok
    assert pyproj.CRS.from_wkt(pdal_wkt) == crs


@pytest.mark.skipif(
    not (has_pdal() and has_pyproj()), reason="PDAL and/or pyproj not found"
)
def test_pdal_understands_our_geotiff_derived_projected_cs():
    crs = pyproj.CRS.from_epsg(3945)
    geotiff_crs_pdal_test(crs)


@pytest.mark.skipif(
    not (has_pdal() and has_pyproj()), reason="PDAL and/or pyproj not found"
)
def test_pdal_understands_our_geotiff_geographic_cs():
    crs = pyproj.CRS.from_epsg(4326)
    geotiff_crs_pdal_test(crs)


@pytest.mark.skipif(
    not (has_pdal() and has_pyproj()), reason="PDAL and/or pyproj not found"
)
def test_pdal_understands_our_geotiff_projected_cs():
    crs = pyproj.CRS.from_epsg(6432)
    geotiff_crs_pdal_test(crs)


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_add_crs_geotiff_compound_projected():
    """
    Test that a compound CRS (projected + vertical) stores the horizontal
    ProjectedCSTypeGeoKey and VerticalCSTypeGeoKey.
    EPSG:5555 = ETRS89 / UTM zone 32N + DHHN92 height
    """
    crs = pyproj.CRS.from_epsg(5555)
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.add_crs(crs)

    geokeys = get_geokeys(header)

    # Horizontal component: ETRS89 / UTM zone 32N = EPSG:25832
    assert geokeys[ProjectedCSTypeGeoKey.id] == 25832
    # Vertical component: DHHN92 height = EPSG:5783
    assert geokeys[VerticalCSTypeGeoKey.id] == 5783


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_add_crs_geotiff_compound_geographic():
    """
    Test that a compound CRS (geographic + vertical) stores the horizontal
    GeographicTypeGeoKey and VerticalCSTypeGeoKey.
    EPSG:9707 = WGS 84 + EGM96 height
    """
    crs = pyproj.CRS.from_epsg(9707)
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.add_crs(crs)

    geokeys = get_geokeys(header)

    # Horizontal component: WGS 84 = EPSG:4326
    assert geokeys[GeographicTypeGeoKey.id] == 4326
    # Vertical component: EGM96 height = EPSG:5773
    assert geokeys[VerticalCSTypeGeoKey.id] == 5773


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_add_crs_geotiff_compound_roundtrip():
    """
    Test that the vertical GeoKeys survive a write/read cycle and that
    ``parse_crs`` reconstructs the compound CRS.
    """
    crs = pyproj.CRS.from_epsg(5555)
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.add_crs(crs)

    las = laspy.LasData(header=header)
    las = laspy.lib.write_then_read_again(las)

    geokeys = get_geokeys(las.header)
    assert geokeys[ProjectedCSTypeGeoKey.id] == 25832
    assert geokeys[VerticalCSTypeGeoKey.id] == 5783

    parsed = las.header.parse_crs()
    assert parsed.is_compound
    assert parsed == crs


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_add_crs_geotiff_compound_vertical_without_epsg():
    """
    Test that a compound CRS whose vertical component has no EPSG code still
    stores the vertical units as a VerticalUnitsGeoKey, so that readers can
    rebuild the vertical component (e.g. an "unknown" vertical datum in metre).
    """
    vertical_crs = pyproj.CRS.from_wkt(
        'VERT_CS["unknown",VERT_DATUM["unknown",2005],'
        'UNIT["metre",1,AUTHORITY["EPSG","9001"]],AXIS["Up",UP]]'
    )
    crs = pyproj.CRS(
        pyproj.crs.CompoundCRS(
            name="WGS 84 / UTM zone 30N + unknown",
            components=[pyproj.CRS.from_epsg(32630), vertical_crs],
        )
    )
    # The vertical component cannot be resolved to an EPSG code
    assert vertical_crs.to_epsg() is None

    header = laspy.LasHeader(point_format=3, version="1.2")
    header.add_crs(crs)

    las = laspy.LasData(header=header)
    las = laspy.lib.write_then_read_again(las)

    geokeys = get_geokeys(las.header)
    # Horizontal component: WGS 84 / UTM zone 30N = EPSG:32630
    assert geokeys[ProjectedCSTypeGeoKey.id] == 32630
    # No EPSG vertical CRS code, so VerticalCSTypeGeoKey must be absent
    assert VerticalCSTypeGeoKey.id not in geokeys
    # The vertical units are stored: metre = EPSG:9001
    assert geokeys[VerticalUnitsGeoKey.id] == 9001

    # parse_crs rebuilds a compound CRS with an unknown vertical datum,
    # keeping the vertical units.
    parsed = las.header.parse_crs()
    assert parsed.is_compound
    assert parsed.sub_crs_list[0].to_epsg() == 32630
    vertical = next(s for s in parsed.sub_crs_list if s.is_vertical)
    assert vertical.axis_info[0].unit_name == "metre"


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_add_crs_geotiff_compound_vertical_custom_unit():
    """
    Test that a compound CRS whose vertical component has neither an EPSG code
    nor an EPSG authority on its unit still stores the vertical units. The unit
    EPSG code is resolved by name/conversion factor (US survey foot = EPSG:9003).
    """
    vertical_crs = pyproj.CRS.from_wkt(
        'VERTCRS["Local Custom Elevation (ftUS)",'
        'VDATUM["My Custom Local Datum"],'
        'CS[vertical,1],'
        'AXIS["gravity-related height (H)",up,'
        'LENGTHUNIT["US survey foot",0.304800609601219]]]'
    )
    crs = pyproj.CRS(
        pyproj.crs.CompoundCRS(
            name="NAD83 / Florida East (ftUS) + Local Custom Elevation",
            components=[pyproj.CRS.from_epsg(2236), vertical_crs],
        )
    )
    # Neither the vertical CRS nor its unit expose an EPSG code
    assert vertical_crs.to_epsg() is None
    assert vertical_crs.axis_info[0].unit_auth_code != "EPSG"

    header = laspy.LasHeader(point_format=3, version="1.2")
    header.add_crs(crs)

    las = laspy.LasData(header=header)
    las = laspy.lib.write_then_read_again(las)

    geokeys = get_geokeys(las.header)
    # Horizontal component: NAD83 / Florida East (ftUS) = EPSG:2236
    assert geokeys[ProjectedCSTypeGeoKey.id] == 2236
    # No EPSG vertical CRS code, so VerticalCSTypeGeoKey must be absent
    assert VerticalCSTypeGeoKey.id not in geokeys
    # The vertical units are resolved and stored: US survey foot = EPSG:9003
    assert geokeys[VerticalUnitsGeoKey.id] == 9003

    parsed = las.header.parse_crs()
    assert parsed.is_compound
    assert parsed.sub_crs_list[0].to_epsg() == 2236
    vertical = next(s for s in parsed.sub_crs_list if s.is_vertical)
    assert vertical.axis_info[0].unit_name == "US survey foot"


@pytest.mark.skipif(not has_pyproj(), reason="pyproj not installed")
def test_preference_option(file_with_both_wkt_and_geotiff_vlrs):
    header = file_with_both_wkt_and_geotiff_vlrs.header

    expected_wkt_crs = """PROJCS["NAD83_2011_Nebraska_ft",GEOGCS["GCS_NAD_1983_2011",DATUM["D_NAD83_NATIONAL_SPATIAL_REFERENCE_SYSTEM_2011",SPHEROID["GRS_1980",6378137,298.257222101]],PRIMEM["Greenwich",0],UNIT["Degree",0.017453292519943295]],PROJECTION["Lambert_Conformal_Conic"],PARAMETER["scale_factor",1],PARAMETER["standard_parallel_1",40],PARAMETER["standard_parallel_2",43],PARAMETER["central_meridian",-100],PARAMETER["latitude_of_origin",39.83333333333334],PARAMETER["false_easting",1640416.666666667],PARAMETER["false_northing",0],UNIT["Foot_US",0.30480060960121924]]"""

    crs = header.parse_crs()
    assert str(crs) == expected_wkt_crs

    crs = header.parse_crs(prefer_wkt=True)
    assert str(crs) == expected_wkt_crs

    # The GeoTIFF keys describe a projected CRS (EPSG:32104) plus a vertical
    # component known only by its units (VerticalUnitsGeoKey), so parse_crs
    # rebuilds a compound CRS with an unknown vertical datum.
    crs = header.parse_crs(prefer_wkt=False)
    assert crs.is_compound
    assert crs.sub_crs_list[0].to_epsg() == 32104
    vertical = next(s for s in crs.sub_crs_list if s.is_vertical)
    assert vertical.axis_info[0].unit_name == "US survey foot"
