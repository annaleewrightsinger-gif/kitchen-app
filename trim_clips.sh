#!/bin/bash
#
# trim_clips.sh
# Auto-trim silence from the START and END of talking-head video clips.
# Keeps everything between the first and last speech; pauses in the MIDDLE
# of the clip are left intact.
#
# Usage:
#   ~/trim_clips.sh /path/to/folder/of/clips
#
# Output:
#   Creates <input_folder>/trimmed/ and writes <name>_trimmed.<ext> per clip.
#
# Requirements: ffmpeg + ffprobe on PATH (you already have these).

set -u

# ---------------------------------------------------------------------------
# Tunable settings -- change these if trims come out too tight or too loose.
# ---------------------------------------------------------------------------
NOISE_THRESHOLD="-35dB"     # audio quieter than this counts as silence
MIN_SILENCE_DURATION="0.3"  # a gap must last at least this long (sec) to count
START_PAD="0"               # back the IN point this many sec INTO the leading
                            #   silence. 0 = dead-tight start (cuts exactly
                            #   where speech begins).
END_BUFFER="0"              # push the OUT point this many sec INTO the trailing
                            #   silence. 0 = dead-tight end (cuts exactly
                            #   where speech ends).
LEAD_EPSILON="0.15"         # first silence must begin within this many sec of 0
                            #   to be treated as leading silence to remove
TAIL_EPSILON="0.15"         # last silence must end within this many sec of the
                            #   clip end to be treated as trailing silence
MERGE_GAP="0.2"             # ffmpeg's silencedetect sometimes reports one
                            #   continuous silence as several adjacent segments
                            #   (a brief blip/breath or filter artifact between
                            #   them). Chain segments separated by less than
                            #   this many sec into a single silence block so
                            #   the whole thing gets trimmed, not just the
                            #   first piece.
MIN_OUTPUT="0.20"           # if the kept segment is shorter than this, skip the
                            #   file (probably all-silence / no speech found)

# Video re-encode settings. Precise cuts require re-encoding: a stream copy
# would snap the cut to the nearest keyframe and ruin the tight trim.
CRF="18"                    # 18 = visually lossless-ish; lower = bigger/better
PRESET="medium"             # x264 speed/size tradeoff
AUDIO_BITRATE="192k"

# ---------------------------------------------------------------------------
# fix_decimal: force a number into a plain decimal WITH a leading zero.
# Mac's ffmpeg build chokes on ".392" -- this makes it "0.392000".
# ---------------------------------------------------------------------------
fix_decimal() {
    awk -v x="$1" 'BEGIN { printf "%.6f", x }'
}

# ---------------------------------------------------------------------------
# Argument / sanity checks
# ---------------------------------------------------------------------------
if [ "$#" -lt 1 ]; then
    echo "Usage: $0 /path/to/folder/of/clips"
    exit 1
fi

INPUT_DIR="${1%/}"          # strip any trailing slash

if [ ! -d "$INPUT_DIR" ]; then
    echo "Error: '$INPUT_DIR' is not a folder."
    exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
    echo "Error: ffmpeg and/or ffprobe not found on PATH."
    exit 1
fi

OUTPUT_DIR="$INPUT_DIR/trimmed"
mkdir -p "$OUTPUT_DIR"

echo "Input folder : $INPUT_DIR"
echo "Output folder: $OUTPUT_DIR"
echo "Silence rule : quieter than ${NOISE_THRESHOLD} for at least ${MIN_SILENCE_DURATION}s"
echo "----------------------------------------------------------------"

TOTAL=0
PROCESSED=0
SKIPPED=0

# ---------------------------------------------------------------------------
# Loop over every .mov/.mp4 (any case) directly inside INPUT_DIR only.
#   -maxdepth 1  keeps us out of the /trimmed subfolder so outputs aren't reused
#   -print0 + read -d ''  handles spaces in filenames safely
#   < <(...)  (process substitution, not a pipe) keeps the counters in this shell
# ---------------------------------------------------------------------------
while IFS= read -r -d '' FILE; do
    TOTAL=$((TOTAL + 1))
    NAME=$(basename "$FILE")
    EXT="${NAME##*.}"
    STEM="${NAME%.*}"
    OUT="$OUTPUT_DIR/${STEM}_trimmed.${EXT}"

    echo "[$TOTAL] $NAME"

    # --- Clip duration -----------------------------------------------------
    RAW_DURATION=$(ffprobe -v error -show_entries format=duration \
        -of default=noprint_wrappers=1:nokey=1 "$FILE" 2>/dev/null)
    if [ -z "$RAW_DURATION" ]; then
        RAW_DURATION=$(ffprobe -v error -select_streams v:0 \
            -show_entries stream=duration \
            -of default=noprint_wrappers=1:nokey=1 "$FILE" 2>/dev/null)
    fi
    if [ -z "$RAW_DURATION" ]; then
        echo "     ! could not read duration -- skipping"
        SKIPPED=$((SKIPPED + 1))
        continue
    fi
    DURATION=$(fix_decimal "$RAW_DURATION")

    # --- Detect silence ----------------------------------------------------
    SILENCE=$(ffmpeg -nostdin -hide_banner -nostats -i "$FILE" \
        -af "silencedetect=noise=${NOISE_THRESHOLD}:d=${MIN_SILENCE_DURATION}" \
        -f null - 2>&1)

    # Pull out the raw numbers. sed strips everything up to the label; awk
    # takes the first field (the number), dropping any "| silence_duration".
    STARTS=$(printf '%s\n' "$SILENCE" | grep 'silence_start' \
        | sed 's/.*silence_start: //' | awk '{ print $1 }')
    ENDS=$(printf '%s\n' "$SILENCE" | grep 'silence_end' \
        | sed 's/.*silence_end: //' | awk '{ print $1 }')

    # --- Walk the starts into an array --------------------------------------
    STARTS_ARR=()
    while IFS= read -r LINE; do
        [ -z "$LINE" ] && continue
        STARTS_ARR+=("$LINE")
    done <<< "$STARTS"
    N_STARTS=${#STARTS_ARR[@]}

    # --- Walk the ends into an array ----------------------------------------
    ENDS_ARR=()
    while IFS= read -r LINE; do
        [ -z "$LINE" ] && continue
        ENDS_ARR+=("$LINE")
    done <<< "$ENDS"
    N_ENDS=${#ENDS_ARR[@]}

    # --- Decide the IN point (trim leading silence) ------------------------
    # Leading silence exists only if the FIRST silence begins right at the top.
    # A silence that starts later is a mid-clip pause and must NOT move the IN.
    # ffmpeg's silencedetect can report one continuous silence as several
    # adjacent segments, so chain segments separated by <= MERGE_GAP into a
    # single leading block instead of stopping at the first one.
    TRIM_START="0"
    if [ "$N_STARTS" -gt 0 ] && [ "$N_ENDS" -gt 0 ]; then
        LEADING=$(awk -v s="${STARTS_ARR[0]}" -v e="$LEAD_EPSILON" \
            'BEGIN { print (s <= e) ? 1 : 0 }')
        if [ "$LEADING" = "1" ]; then
            LEAD_END="${ENDS_ARR[0]}"
            i=1
            while [ "$i" -lt "$N_STARTS" ] && [ "$i" -lt "$N_ENDS" ]; do
                CONTIGUOUS=$(awk -v s="${STARTS_ARR[$i]}" -v e="$LEAD_END" -v m="$MERGE_GAP" \
                    'BEGIN { print ((s - e) <= m) ? 1 : 0 }')
                [ "$CONTIGUOUS" != "1" ] && break
                LEAD_END="${ENDS_ARR[$i]}"
                i=$((i + 1))
            done
            TRIM_START="$LEAD_END"
        fi
    fi

    # --- Decide the OUT point (trim trailing silence) ----------------------
    # The last silence reaches the end if it never closed (more starts than
    # ends) OR its close lands within TAIL_EPSILON of the clip end. Same
    # chaining as above, walked backwards, to absorb adjacent segments.
    TRIM_END="$DURATION"
    if [ "$N_STARTS" -gt "$N_ENDS" ] && [ "$N_STARTS" -gt 0 ]; then
        j=$((N_STARTS - 1))
        TRAIL_START="${STARTS_ARR[$j]}"
        while [ "$j" -gt 0 ]; do
            CONTIGUOUS=$(awk -v s="${STARTS_ARR[$j]}" -v e="${ENDS_ARR[$((j - 1))]}" -v m="$MERGE_GAP" \
                'BEGIN { print ((s - e) <= m) ? 1 : 0 }')
            [ "$CONTIGUOUS" != "1" ] && break
            j=$((j - 1))
            TRAIL_START="${STARTS_ARR[$j]}"
        done
        TRIM_END="$TRAIL_START"
    elif [ "$N_ENDS" -gt 0 ] && [ "$N_STARTS" -gt 0 ]; then
        LAST=$((N_ENDS - 1))
        REACHES_END=$(awk -v le="${ENDS_ARR[$LAST]}" -v d="$DURATION" -v e="$TAIL_EPSILON" \
            'BEGIN { print ((d - le) <= e) ? 1 : 0 }')
        if [ "$REACHES_END" = "1" ]; then
            j="$LAST"
            TRAIL_START="${STARTS_ARR[$j]}"
            while [ "$j" -gt 0 ]; do
                CONTIGUOUS=$(awk -v s="${STARTS_ARR[$j]}" -v e="${ENDS_ARR[$((j - 1))]}" -v m="$MERGE_GAP" \
                    'BEGIN { print ((s - e) <= m) ? 1 : 0 }')
                [ "$CONTIGUOUS" != "1" ] && break
                j=$((j - 1))
                TRAIL_START="${STARTS_ARR[$j]}"
            done
            TRIM_END="$TRAIL_START"
        fi
    fi

    # --- Apply pad/buffer and clamp inside the clip ------------------------
    TRIM_START=$(awk -v s="$TRIM_START" -v pad="$START_PAD" \
        'BEGIN { v = s - pad; if (v < 0) v = 0; printf "%.6f", v }')
    TRIM_END=$(awk -v en="$TRIM_END" -v buf="$END_BUFFER" -v d="$DURATION" \
        'BEGIN { v = en + buf; if (v > d) v = d; printf "%.6f", v }')

    SEG=$(awk -v a="$TRIM_START" -v b="$TRIM_END" 'BEGIN { printf "%.6f", b - a }')

    # --- Guard against empty / inverted segments (all-silence clips) -------
    TOO_SHORT=$(awk -v s="$SEG" -v m="$MIN_OUTPUT" 'BEGIN { print (s < m) ? 1 : 0 }')
    if [ "$TOO_SHORT" = "1" ]; then
        echo "     ! no usable speech found (segment ${SEG}s) -- skipping"
        SKIPPED=$((SKIPPED + 1))
        continue
    fi

    echo "     duration ${DURATION}s  ->  keep ${TRIM_START}s to ${TRIM_END}s (${SEG}s)"

    # --- Cut. Output seeking (-ss/-t AFTER -i) is frame-accurate. We
    #     re-encode (not stream copy) so the cut lands exactly. ONE input ->
    #     ONE output, and there is no separate "final segment" step, so clips
    #     are never duplicated.
    if ffmpeg -nostdin -hide_banner -loglevel error -y \
        -i "$FILE" -ss "$TRIM_START" -t "$SEG" \
        -c:v libx264 -crf "$CRF" -preset "$PRESET" -pix_fmt yuv420p \
        -c:a aac -b:a "$AUDIO_BITRATE" \
        -movflags +faststart \
        "$OUT" 2>/dev/null; then
        echo "     -> $OUT"
        PROCESSED=$((PROCESSED + 1))
    else
        echo "     ! ffmpeg failed on this file -- skipping"
        SKIPPED=$((SKIPPED + 1))
    fi

done < <(find "$INPUT_DIR" -maxdepth 1 -type f \
    \( -iname '*.mov' -o -iname '*.mp4' \) -print0)

echo "----------------------------------------------------------------"
echo "Found $TOTAL clip(s): $PROCESSED trimmed, $SKIPPED skipped."
if [ "$TOTAL" -eq 0 ]; then
    echo "No .mov or .mp4 files found directly inside $INPUT_DIR."
fi
