#include <debug/sahtrace.h>
#include <amxc/amxc.h>
#include <amxp/amxp_signal.h>
#include <amxd/amxd_dm.h>
#include <amxd/amxd_object.h>
#include <amxc/amxc_variant.h>

#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <string.h>

#include "anomaly_detection.h"

#define ME "anomaly-detection"

static struct {
    amxd_dm_t* dm;
    amxo_parser_t* parser;
} anomaly_detection_ctx;

static void log_message(const char* message) {
    SAH_TRACEZ_INFO(ME, "%s", message);
}

static bool get_enable_value(const char* param) {
    amxd_object_t* obj = amxd_dm_get_object(anomaly_detection_ctx.dm, "AIServices.AnomalyDetection");
    if (!obj) {
        SAH_TRACEZ_ERROR(ME, "AnomalyDetection object not found");
        return false;
    }
    const amxc_var_t* val = amxd_object_get_param_value(obj, param);
    return val ? amxc_var_dyncast(bool, val) : false;
}

static int anomaly_detection_init(amxd_dm_t* dm, amxo_parser_t* parser) {
    anomaly_detection_ctx.dm = dm;
    anomaly_detection_ctx.parser = parser;
    log_message("Anomaly Detection component initialized");

    bool enabled = get_enable_value("Enable");
    if (!enabled) {
        log_message("Anomaly Detection disabled at startup.");
    } else {
        log_message("Anomaly Detection is enabled.");
    }

    return 0;
}

static int anomaly_detection_cleanup(UNUSED amxd_dm_t* dm, UNUSED amxo_parser_t* parser) {
    anomaly_detection_ctx.dm = NULL;
    anomaly_detection_ctx.parser = NULL;
    log_message("Anomaly Detection component cleaned up");
    return 0;
}

void _anomaly_detection_enable_changed(const char* const sig_name,
                                      const amxc_var_t* const data,
                                      void* const priv) {
    (void)sig_name;
    (void)priv;

    amxc_var_t* params = GET_ARG(data, "parameters");
    if(params == NULL) {
        return;
    }

    amxc_var_t* enable_var = GET_ARG(params, "Enable");
    if(enable_var == NULL) {
        return;
    }

    bool enabled = amxc_var_constcast(bool, GET_ARG(enable_var, "to"));

    if (enabled) {
        log_message("Enable changed to true");
    } else {
        log_message("Enable changed to false");
    }
}

amxd_status_t _process_data_read(amxd_object_t* object,
                             amxd_param_t* param,
                             amxd_action_t reason,
                             const amxc_var_t* args,
                             amxc_var_t* retval,
                             void* priv) {
    (void)object;
    (void)param;
    (void)args;
    (void)priv;

    if (reason != action_param_read) {
        return amxd_status_function_not_implemented;
    }

    FILE* fp = popen("ps -eo pid,cmd,%cpu,%mem --sort=-%cpu", "r");
    if (!fp) {
        amxc_var_set(cstring_t, retval, "");
        return amxd_status_ok;
    }

    size_t capacity = 4096;
    size_t length = 0;
    char* buffer = malloc(capacity);
    if (!buffer) {
        pclose(fp);
        amxc_var_set(cstring_t, retval, "");
        return amxd_status_ok;
    }
    buffer[0] = '\0';
    SAH_TRACEZ_INFO(ME, "Buffer created with capacity %zu", capacity);

    char chunk[512];
    while (fgets(chunk, sizeof(chunk), fp)) {
        size_t chunk_len = strlen(chunk);
        if (length + chunk_len + 1 > capacity) {
            capacity *= 2;
            SAH_TRACEZ_INFO(ME, "Buffer resized to capacity %zu", capacity);
            char* new_buffer = realloc(buffer, capacity);
            if (!new_buffer) {
                break;
            }
            buffer = new_buffer;
        }
        strcpy(buffer + length, chunk);
        length += chunk_len;
    }
    pclose(fp);

    SAH_TRACEZ_INFO(ME, "Buffer returns total %zu bytes. Content:\n%s", length, buffer);
    amxc_var_clean(retval);
    amxc_var_set(cstring_t, retval, buffer);

    free(buffer);
    SAH_TRACEZ_INFO(ME, "Buffer cleared and memory freed");

    return amxd_status_ok;
}

amxd_dm_t* anomaly_detection_get_dm(void) {
    return anomaly_detection_ctx.dm;
}

amxo_parser_t* anomaly_detection_get_parser(void) {
    return anomaly_detection_ctx.parser;
}

amxc_var_t* anomaly_detection_get_config(void) {
    return &(anomaly_detection_ctx.parser->config);
}

int _anomaly_detection_main(int reason, amxd_dm_t* dm, amxo_parser_t* parser) {
    switch (reason) {
        case AMXO_START: return anomaly_detection_init(dm, parser);
        case AMXO_STOP:  return anomaly_detection_cleanup(dm, parser);
        default:         return 0;
    }
}