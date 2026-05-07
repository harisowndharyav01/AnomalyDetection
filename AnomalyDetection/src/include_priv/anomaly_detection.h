#ifndef __ANOMALY_DETECTION_H__
#define __ANOMALY_DETECTION_H__

#ifdef __cplusplus
extern "C"
{
#endif

#include <amxrt/amxrt.h>
#include <amxd/amxd_object.h>
#include <amxd/amxd_object_event.h>
#include <amxd/amxd_transaction.h>
#include <amxd/amxd_action.h>
#include <amxo/amxo_save.h>
#include <amxc/amxc.h>
#include <amxc/amxc_macros.h>
#include <amxp/amxp.h>
#include <amxd/amxd_dm.h>
#include <amxb/amxb.h>
#include <amxo/amxo.h>
#include <amxp/amxp_timer.h>
#include <amxd/amxd_parameter.h>
#include <amxd/amxd_path.h>
#include <amxd/amxd_function.h>
#include <amxd/amxd_object_function.h>

int _anomaly_detection_main(int reason, amxd_dm_t* dm, amxo_parser_t* parser);

void _anomaly_detection_enable_changed(const char* const sig_name, const amxc_var_t* const data, void* const priv);

amxd_status_t _process_data_read(amxd_object_t* object,
                             amxd_param_t* param,
                             amxd_action_t reason,
                             const amxc_var_t* args,
                             amxc_var_t* retval,
                             void* priv);

// Accessors
amxd_dm_t* anomaly_detection_get_dm(void);
amxo_parser_t* anomaly_detection_get_parser(void);
amxc_var_t* anomaly_detection_get_config(void);

#ifdef __cplusplus
}
#endif

#endif // __ANOMALY_DETECTION_H__