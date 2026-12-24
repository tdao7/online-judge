#!/bin/sh
# ============================================================================
# DMOJ SCSS Build Pipeline — VCODER Design System
# Compiles explicit entrypoint SCSS files (never copies stale .css files)
# and strips inline sourcemaps for slim production CSS assets.
# ============================================================================

set -e

if ! [ -x "$(command -v sass)" ]; then
  echo 'Error: sass is not installed. Please install Dart Sass.' >&2
  exit 1
fi

HAS_POSTCSS=false
if [ -x "$(command -v postcss)" ] && [ -x "$(command -v autoprefixer)" ]; then
  HAS_POSTCSS=true
else
  echo 'Notice: postcss or autoprefixer not found in PATH; compiling via direct Dart Sass.'
fi

cd "$(dirname "$0")" || exit

cleanup() {
  rm -f resources/vars.scss
  rm -rf sass_processed
}
trap cleanup EXIT INT TERM

# NOTE: roadmap.css is maintained directly on production styling (roadmap.scss is older);
# exclude it here until roadmap.scss is reconciled so rebuilds never regress /roadmap/.
ENTRYPOINTS="ace-dmoj featherlight martor-description select2-dmoj style problems-list problem-workspace submissions-list submission-drawer contests-list contest-workspace rankings-list user-profile dashboard auth-workspace"

build_style() {
  THEME_NAME="$1"
  TARGET_DIR="$2"

  echo "=========================================="
  echo "Building $THEME_NAME style -> $TARGET_DIR..."
  echo "=========================================="

  rm -rf sass_processed
  mkdir -p sass_processed "$TARGET_DIR"

  cp "resources/vars-$THEME_NAME.scss" resources/vars.scss

  CSS_FILES=""
  for name in $ENTRYPOINTS; do
    sass --no-source-map "resources/${name}.scss" "sass_processed/${name}.css"
    CSS_FILES="$CSS_FILES sass_processed/${name}.css"
  done

  if [ "$HAS_POSTCSS" = true ]; then
    echo "Running PostCSS with Autoprefixer (--no-map)..."
    # shellcheck disable=SC2086
    postcss $CSS_FILES --no-map --verbose --use autoprefixer -d "$TARGET_DIR"
  else
    echo "Copying compiled CSS directly to $TARGET_DIR..."
    # shellcheck disable=SC2086
    cp $CSS_FILES "$TARGET_DIR/"
  fi

  cleanup
  echo "Successfully built $THEME_NAME style!"
}

TARGET_THEME="${1:-all}"

case "$TARGET_THEME" in
  vcoder)
    build_style 'vcoder' 'resources'
    ;;
  default)
    build_style 'default' 'resources'
    ;;
  dark)
    build_style 'dark' 'resources/dark'
    ;;
  all)
    build_style 'vcoder' 'resources'
    build_style 'dark' 'resources/dark'
    ;;
  *)
    echo "Usage: $0 [vcoder|default|dark|all]"
    exit 1
    ;;
esac
