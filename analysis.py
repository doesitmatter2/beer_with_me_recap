import json
import os
from time import sleep 
import matplotlib
# Use Agg backend for non-interactive use (comment out if running interactively)
# matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.image as mpimg
from matplotlib.offsetbox import OffsetImage, AnnotationBbox
import cartopy
import cartopy.crs as ccrs
import pandas as pd
from collections import deque
import subprocess
import shutil

import cartopy.feature as cfeature
import cartopy.io.img_tiles as cimgt
import warnings

# Suppress warning messages
warnings.filterwarnings('ignore')

# ========== CONFIGURATION ==========
USE_ONLINE_TILES = False  # Set to True to use online tiles (requires internet)

# Tile Provider Options (only used if USE_ONLINE_TILES=True):
# 'google_satellite' - High detail satellite imagery
# 'google_terrain'   - Terrain with elevation
# 'osm'              - OpenStreetMap (good for streets)
# 'stamen_terrain'   - Stamen terrain (very detailed)
TILE_PROVIDER = 'google_satellite'

# Zoom Level (1-20, higher = more detail)
ZOOM_LEVEL = 15  # 15 = city block detail, 18 = street level

# Detail Level Preset (overrides individual settings)
# 'low'    - Basic map, no cities
# 'medium' - Rivers, lakes, country borders, major cities (>500k)
# 'high'   - All features, many cities (>100k), higher detail
# 'ultra'  - Maximum detail with online tiles, all cities (>50k)
DETAIL_LEVEL = 'medium'  # 'low', 'medium', 'high', 'ultra'

# City label population threshold (lower = more labels)
# Auto-set by DETAIL_LEVEL, but can override here
CITY_POPULATION_THRESHOLD = None  # Auto: 500k (high), 100k (ultra)

# ========== VIDEO CONFIGURATION ==========
SAVE_ANIMATION_FRAMES = True  # Enable to save frames for video creation
OUTPUT_VIDEO = 'beer_journey.mp4'  # Output video filename
VIDEO_FPS = 2  # Frames per second (lower = slower animation)
VIDEO_QUALITY = 24  # FFmpeg CRF (0-28, lower = better quality)
FRAMES_DIR = 'animation_frames'

# ========== END CONFIGURATION ==========

# Apply detail level presets
if DETAIL_LEVEL == 'low':
    ZOOM_LEVEL = 10
    CITY_POPULATION_THRESHOLD = 1000000
elif DETAIL_LEVEL == 'medium':
    ZOOM_LEVEL = 12
    CITY_POPULATION_THRESHOLD = 500000
elif DETAIL_LEVEL == 'high':
    ZOOM_LEVEL = 15
    CITY_POPULATION_THRESHOLD = 100000
elif DETAIL_LEVEL == 'ultra':
    USE_ONLINE_TILES = True
    ZOOM_LEVEL = 18
    CITY_POPULATION_THRESHOLD = 50000

# Set city threshold to default if not manually specified
if CITY_POPULATION_THRESHOLD is None:
    CITY_POPULATION_THRESHOLD = 500000

# Initialize tiles variable
tiles = None
projection = ccrs.PlateCarree()

# Try to load online tiles if enabled
if USE_ONLINE_TILES:
    try:
        provider = TILE_PROVIDER.lower()
        
        if provider == 'google_satellite':
            tiles = cimgt.GoogleTiles(style='satellite')
            print(f"Attempting to load Google satellite tiles (zoom {ZOOM_LEVEL})...")
        elif provider == 'google_terrain':
            tiles = cimgt.GoogleTiles(style='terrain')
            print(f"Attempting to load Google terrain tiles (zoom {ZOOM_LEVEL})...")
        elif provider == 'osm':
            tiles = cimgt.OSM()
            print(f"Attempting to load OpenStreetMap tiles (zoom {ZOOM_LEVEL})...")
        elif provider == 'stamen_terrain':
            tiles = cimgt.Stamen('terrain-background')
            print(f"Attempting to load Stamen terrain tiles (zoom {ZOOM_LEVEL})...")
        else:
            tiles = cimgt.GoogleTiles(style='satellite')
            print(f"Unknown provider, using Google satellite (zoom {ZOOM_LEVEL})...")
        
        projection = tiles.crs
        print("✓ Online tiles loaded successfully")
    except Exception as e:
        print(f"✗ Online tiles failed ({e}), falling back to offline...")
        tiles = None

if tiles is None:
    print("Using offline Natural Earth imagery")

json_path = os.path.join(os.path.dirname(__file__), 'history_Total.json')

def load_history():
    with open(json_path, 'r') as f:
        history = json.load(f)
        history = pd.DataFrame(history)
    return history

history = load_history()

# Filter by calendar year (set to None to show all years)
YEAR = 2021  # e.g., 2024 to show only 2024 data

if YEAR is not None:
    # Convert to datetime if needed and filter by year
    if not pd.api.types.is_datetime64_any_dtype(history['timestamp']):
        history['timestamp'] = pd.to_datetime(history['timestamp'], utc=True)
    history = history[history['timestamp'].dt.year == YEAR]
    print(f"Filtered to {len(history)} points in year {YEAR}")
else:
    print(f"Showing all {len(history)} points")

# Calculate bounding box with padding
min_lon = history['longitude'].min()
max_lon = history['longitude'].max()
min_lat = history['latitude'].min()
max_lat = history['latitude'].max()

# Add 10% padding to the bounding box
lon_range = max_lon - min_lon
lat_range = max_lat - min_lat
padding_lon = lon_range * 0.1 if lon_range > 0 else 1
padding_lat = lat_range * 0.1 if lat_range > 0 else 1

extent = [
    min_lon - padding_lon,
    max_lon + padding_lon,
    min_lat - padding_lat,
    max_lat + padding_lat
]

fig, ax = plt.subplots(figsize=(14, 12), subplot_kw={"projection": projection})
ax.set_extent(extent, crs=ccrs.PlateCarree())

# Enable clipping to map extent - prevents content from rendering outside boundaries
ax.set_clip_on(True)

# Set fixed layout for consistent frame dimensions in video
plt.subplots_adjust(left=0.05, right=0.95, top=0.95, bottom=0.05)
fig.set_size_inches(14, 12, forward=True)

# Load background imagery (online or offline)
if tiles is not None:
    try:
        # Use online satellite tiles
        ax.add_image(tiles, ZOOM_LEVEL)
        print(f"✓ {TILE_PROVIDER.replace('_', ' ').upper()} tiles at zoom {ZOOM_LEVEL} | Cities: {CITY_POPULATION_THRESHOLD:,}+")
    except Exception as e:
        print(f"✗ Failed to display online tiles ({e}), using offline fallback...")
        tiles = None

if tiles is None:
    # Fallback to high-resolution Natural Earth imagery (offline) with detailed features
    try:
        # Base map
        ax.stock_img()
        
        # Color shading for land and ocean
        land = cartopy.feature.LAND
        ocean = cartopy.feature.OCEAN
        ax.add_feature(ocean, facecolor='#b3d9ff', edgecolor='none', zorder=0)
        ax.add_feature(land, facecolor='#f0e8d8', edgecolor='none', zorder=0)
        
        # Water features with styling
        ax.add_feature(cartopy.feature.LAKES, facecolor='#b3d9ff', edgecolor='#4da6ff', 
                      linewidth=0.5, zorder=1)
        ax.add_feature(cartopy.feature.RIVERS, facecolor='none', edgecolor='#4da6ff', 
                      linewidth=0.7, alpha=0.6, zorder=1)
        
        # Coastlines and borders
        ax.coastlines(resolution='50m', linewidth=1, color='#336699', zorder=2)
        ax.add_feature(cartopy.feature.BORDERS, linestyle='--', color='#666666', 
                      alpha=0.4, linewidth=1, zorder=2)
        ax.add_feature(cartopy.feature.STATES, linestyle=':', color='#cccccc', 
                      alpha=0.3, linewidth=0.3, zorder=1)
        
        print(f"Offline map - Detail Level: {DETAIL_LEVEL.upper()} | City threshold: {CITY_POPULATION_THRESHOLD:,}")
        print("Features: rivers, lakes, color shading, borders, and cities (added after animation)")
    except:
        # Final fallback to default stock imagery
        ax.stock_img()
        print("Using basic offline imagery")

# Create color mapping for glasstypes (fallback for image loading failures)
glass_types = history['glassType'].unique() if 'glassType' in history.columns else []
color_map = {}
colors = ['red', 'blue', 'green', 'orange', 'purple', 'brown', 'pink', 'gray', 'olive', 'cyan']

for idx, glass_type in enumerate(glass_types):
    color_map[glass_type] = colors[idx % len(colors)]

print(f"Glass types: {glass_types}")

# Mapping from data glass types to image file names
glass_type_to_image_name = {
    'Beer': 'beer',
    'BeerKolsch': 'kolsch',
    'BeerMass': 'mass',
    'BeerStout': 'stout',
    'BeerWheat': 'wheat_beer',
    'Champagne': 'champagne',
    'Cider': 'cider',
    'CiderRibbed': 'cider_ribbed',
    'Cocktail': 'cocktail',
    'Grog': 'grogg',
    'GrogCubaLibre': 'cuba_libre',
    'Rum': 'rum',
    'Shot': 'shot',
    'Whisky': 'whisky',
    'WineMulled': 'wine_mulled',
    'WineRed': 'wine_red',
    'WineRose': 'wine_rose',
    'WineWhite': 'wine_white',
}

# Image directory
EXPORT_DIR = './export'  # Local export folder with beer images
if not os.path.exists(EXPORT_DIR):
    EXPORT_DIR = 'export'  # drink icons from the app (not in the repository)

# Image cache for performance
image_cache = {}

def load_beer_image(glass_type, zoom=0.15):
    """Load beer image for glass type. Returns OffsetImage or None if not found."""
    if glass_type in image_cache:
        return image_cache[glass_type]
    
    # Get the image file name for this glass type
    image_name = glass_type_to_image_name.get(glass_type)
    if not image_name:
        print(f"Warning: No image mapping for glass type '{glass_type}'")
        return None
    
    # Try the version without _button first, then with _button
    for suffix in ['', '_button']:
        image_path = f'{EXPORT_DIR}/{image_name}{suffix}.webp'
        
        if os.path.exists(image_path):
            try:
                img = mpimg.imread(image_path)
                offset_image = OffsetImage(img, zoom=zoom)
                image_cache[glass_type] = offset_image
                return offset_image
            except Exception as e:
                print(f"Warning: Could not load image {image_path}: {e}")
                return None
    
    # If no image found, cache None to avoid repeated lookups
    image_cache[glass_type] = None
    return None

# Pre-load images
print("Loading beer images...")
loaded_images = {}
for glass_type in glass_types:
    img = load_beer_image(glass_type)
    if img:
        loaded_images[glass_type] = True
        print(f"  ✓ {glass_type}")
    else:
        loaded_images[glass_type] = False
        print(f"  ✗ {glass_type} (will use colored dot)")

# Function to create video from frames
def create_video_from_frames(frames_dir, output_video, fps=2, quality=24):
    """Create MP4 video from PNG frames using FFmpeg."""
    if not os.path.exists(frames_dir):
        print(f"✗ Frames directory not found: {frames_dir}")
        return False
    
    # Check if ffmpeg is available
    if not shutil.which('ffmpeg'):
        print("✗ FFmpeg not found. Install with: sudo apt-get install ffmpeg")
        return False
    
    # Count frames
    frames = sorted([f for f in os.listdir(frames_dir) if f.endswith('.png')])
    if not frames:
        print(f"✗ No PNG frames found in {frames_dir}")
        return False
    
    print(f"\n📹 Creating video from {len(frames)} frames...")
    print(f"   Frames directory: {frames_dir}")
    print(f"   Output: {output_video}")
    print(f"   FPS: {fps}, Quality: {quality}")
    
    # FFmpeg command with scale filter to ensure even dimensions
    input_pattern = os.path.join(frames_dir, 'frame_%06d.png')
    cmd = [
        'ffmpeg', '-y',  # Overwrite output file
        '-framerate', str(fps),
        '-i', input_pattern,
        '-c:v', 'libx264',
        '-crf', str(quality),
        '-pix_fmt', 'yuv420p',
        '-vf', 'scale=trunc(iw/2)*2:trunc(ih/2)*2',  # Scale to even dimensions
        output_video
    ]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode == 0:
            file_size = os.path.getsize(output_video) / (1024*1024)
            print(f"✓ Video created successfully: {output_video} ({file_size:.1f} MB)")
            return True
        else:
            print(f"✗ FFmpeg error: {result.stderr}")
            return False
    except subprocess.TimeoutExpired:
        print("✗ Video creation timed out")
        return False
    except Exception as e:
        print(f"✗ Error creating video: {e}")
        return False

# Pre-load city data for animation if using offline map
plotted_cities = set()  # Track which cities have been plotted
city_records = []

if tiles is None:  # Only for offline maps
    try:
        from cartopy.io import shapereader
        cities_shp = shapereader.natural_earth(resolution='10m', category='cultural', name='populated_places')
        reader = shapereader.Reader(cities_shp)
        
        # Load all city records
        for record in reader.records():
            try:
                if 'NAME' in record.attributes and 'POP_MAX' in record.attributes:
                    lon = record.geometry.x
                    lat = record.geometry.y
                    pop = record.attributes['POP_MAX']
                    if pop >= CITY_POPULATION_THRESHOLD:
                        city_records.append((lon, lat, record.attributes['NAME'], pop))
            except:
                continue
    except:
        pass

# Plot all points with animation (one after another) - map only extends, never shrinks
last_points = deque(maxlen=100)  # Keep only the last 100 points
max_extent = None  # Track the maximum extent shown so far

# Convert timestamp to date and group data by date
history['date'] = pd.to_datetime(history['timestamp'], utc=True).dt.date
grouped_by_date = history.groupby('date')

# Get date range including gaps
all_dates = pd.date_range(start=history['date'].min(), end=history['date'].max(), freq='D').date
print(f"Date range: {all_dates[0]} to {all_dates[-1]} ({len(all_dates)} days total)")
print(f"Days with data: {len(grouped_by_date)}")

# Plot all points with animation by day - map only extends, never shrinks
last_points = deque(maxlen=100)  # Keep only the last 100 points
max_extent = None  # Track the maximum extent shown so far
date_text = ax.text(0.02, 0.98, '', transform=ax.transAxes, fontsize=14, 
                    verticalalignment='top', fontweight='bold',
                    bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.8))

# Prepare frames directory for video
frame_counter = 0
if SAVE_ANIMATION_FRAMES:
    if os.path.exists(FRAMES_DIR):
        shutil.rmtree(FRAMES_DIR)
    os.makedirs(FRAMES_DIR)
    print(f"Saving animation frames to {FRAMES_DIR}/")

# Track which frame number to save
saved_frame_count = 0

for current_date in all_dates:
    # Update date display
    date_text.set_text(f"Date: {current_date.strftime('%Y-%m-%d')}")
    
    if current_date in grouped_by_date.groups:
        # Plot all points for this date
        day_data = grouped_by_date.get_group(current_date)
        
        for i, row in day_data.iterrows():
            longitude = row['longitude']
            latitude = row['latitude']
            
            # Get glass type and corresponding color
            if 'glassType' in history.columns:
                glass_type = row['glassType']
                dot_color = color_map.get(glass_type, 'red')
            else:
                glass_type = None
                dot_color = 'red'
            
            # Try to use image, fall back to colored dot
            image_plotted = False
            if glass_type and loaded_images.get(glass_type, False):
                try:
                    img = load_beer_image(glass_type)
                    if img is not None:
                        ab = AnnotationBbox(img, (longitude, latitude), 
                                          frameon=False, xycoords='data',
                                          transform=ccrs.PlateCarree())
                        ax.add_artist(ab)
                        image_plotted = True
                except Exception as e:
                    print(f"Warning: Could not plot image for {glass_type}: {e}")
            
            # Fallback to colored dot if no image
            if not image_plotted:
                ax.scatter(longitude, latitude, color=dot_color, s=30, 
                         transform=ccrs.PlateCarree(), zorder=5)
            
            last_points.append((longitude, latitude))
        
        # Expand map view - only extend, never shrink
        if len(last_points) >= 2:
            lons = [p[0] for p in last_points]
            lats = [p[1] for p in last_points]
            
            min_lon_recent = min(lons)
            max_lon_recent = max(lons)
            min_lat_recent = min(lats)
            max_lat_recent = max(lats)
            
            # Add padding
            lon_range = max_lon_recent - min_lon_recent
            lat_range = max_lat_recent - min_lat_recent
            padding_lon = lon_range * 0.2 if lon_range > 0 else 1
            padding_lat = lat_range * 0.2 if lat_range > 0 else 1
            
            new_extent = [
                min_lon_recent - padding_lon,
                max_lon_recent + padding_lon,
                min_lat_recent - padding_lat,
                max_lat_recent + padding_lat
            ]
            
            # Only expand, never shrink: extend bounds if new extent is larger
            if max_extent is None:
                max_extent = new_extent
            else:
                max_extent[0] = min(max_extent[0], new_extent[0])  # Extend west
                max_extent[1] = max(max_extent[1], new_extent[1])  # Extend east
                max_extent[2] = min(max_extent[2], new_extent[2])  # Extend south
                max_extent[3] = max(max_extent[3], new_extent[3])  # Extend north
            
            ax.set_extent(max_extent, crs=ccrs.PlateCarree())
            
            # Plot cities within current extent (only if not already plotted)
            if tiles is None and city_records:
                extent_min_lon, extent_max_lon, extent_min_lat, extent_max_lat = max_extent
                for lon, lat, city_name, pop in city_records:
                    city_id = (lon, lat)
                    if city_id not in plotted_cities:
                        # Check if city is within current extent
                        if extent_min_lon <= lon <= extent_max_lon and extent_min_lat <= lat <= extent_max_lat:
                            ax.scatter(lon, lat, color='#000000', s=15, transform=ccrs.PlateCarree(), zorder=3)
                            ax.text(lon, lat, city_name, fontsize=6, ha='center', 
                                   transform=ccrs.PlateCarree(), zorder=4,
                                   bbox=dict(boxstyle='round,pad=0.2', facecolor='white', 
                                            alpha=0.6, edgecolor='gray', linewidth=0.5))
                            plotted_cities.add(city_id)
        
        # Pause for day with data (shows all points for the day)
        plt.pause(0.5)
    else:
        # Day with no data - just show the date
        plt.pause(0.01)
    
    # Save frame for video (every day, data or not)
    if SAVE_ANIMATION_FRAMES:
        frame_path = os.path.join(FRAMES_DIR, f'frame_{saved_frame_count:06d}.png')
        # Use fixed output size for consistent aspect ratio across all frames
        fig.savefig(frame_path, dpi=100, pad_inches=0)
        saved_frame_count += 1

print(f"Timeline complete - {len(plotted_cities)} cities displayed")

# Add legend for glass types
if 'glassType' in history.columns and color_map:
    from matplotlib.patches import Patch
    legend_elements = [Patch(facecolor=color_map[glass_type], label=glass_type) 
                      for glass_type in glass_types]
    ax.legend(handles=legend_elements, loc='upper left', fontsize=8, title='Glass Type')

# Create video if frames were saved
if SAVE_ANIMATION_FRAMES:
    print()
    create_video_from_frames(FRAMES_DIR, OUTPUT_VIDEO, fps=VIDEO_FPS, quality=VIDEO_QUALITY)
    # Optionally clean up frames after video creation
    # shutil.rmtree(FRAMES_DIR)
        
plt.show()  