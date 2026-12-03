/* Motion worker: SprongMotion-14M text-to-motion -> BVH (decision #44). Built against the pinned runtime in
 * venvs/sprongmotion/ by orchestrator/motion.py; imports nothing from the orchestrator.
 *
 *   sprongmotion_gen MODEL.gguf BLOCKS.tsv OUT.bvh
 *
 * BLOCKS.tsv: one block per line, "seconds<TAB>seed<TAB>prompt"; blocks play back to back with pinned seams
 * (sm_generate_timeline). A first line "#loop" makes a seamless cycle (single block only). Exit 0 on success,
 * 66 when the model rejects the request, 78 when the model cannot be loaded. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "sprongmotion.h"

#define MAX_BLOCKS 64

int main(int argc, char **argv) {
    if (argc != 4) {
        fprintf(stderr, "usage: %s model.gguf blocks.tsv out.bvh\n", argv[0]);
        return 2;
    }
    sm_model model = sm_load_model(argv[1]);
    if (!sm_is_model_valid(model)) {
        fprintf(stderr, "model: %s\n", sm_get_error());
        return 78;
    }
    FILE *in = fopen(argv[2], "r");
    if (!in) {
        fprintf(stderr, "cannot read %s\n", argv[2]);
        return 2;
    }
    static char lines[MAX_BLOCKS][1024];
    sm_block blocks[MAX_BLOCKS];
    int n = 0, loop = 0;
    char buf[1024];
    while (fgets(buf, sizeof buf, in)) {
        buf[strcspn(buf, "\r\n")] = 0;
        if (!buf[0]) continue;
        if (strcmp(buf, "#loop") == 0) { loop = 1; continue; }
        if (n == MAX_BLOCKS) { fprintf(stderr, "more than %d blocks\n", MAX_BLOCKS); return 2; }
        strcpy(lines[n], buf);
        char *secs = strtok(lines[n], "\t"), *seed = strtok(NULL, "\t"), *prompt = strtok(NULL, "");
        if (!secs || !seed || !prompt) { fprintf(stderr, "bad block line: %s\n", buf); return 2; }
        memset(&blocks[n], 0, sizeof blocks[n]);
        blocks[n].prompt = prompt;
        blocks[n].seconds = (float)atof(secs);
        blocks[n].seed = atoi(seed);
        n++;
    }
    fclose(in);
    if (n == 0) { fprintf(stderr, "no blocks\n"); return 2; }
    sm_options opt = sm_default_options(model);
    opt.foot_lock = true;
    sm_motion motion;
    if (loop && n == 1) {
        opt.loop = true;
        opt.seconds = blocks[0].seconds;
        opt.seed = blocks[0].seed;
        motion = sm_generate_motion_ex(model, blocks[0].prompt, opt);
    } else {
        motion = sm_generate_timeline(model, blocks, n, opt);
    }
    if (!sm_is_motion_valid(motion)) {
        fprintf(stderr, "generate: %s\n", sm_get_error());
        sm_unload_model(model);
        return 66;
    }
    int ok = sm_export_motion_bvh(motion, argv[3]);
    if (!ok) fprintf(stderr, "bvh: %s\n", sm_get_error());
    printf("{\"frames\": %d, \"fps\": %d, \"blocks\": %d}\n", motion.frame_count, motion.fps, n);
    sm_unload_motion(motion);
    sm_unload_model(model);
    return ok ? 0 : 66;
}
