const t = flow.get('ex_target') || {};
return {
    payload: {
        devEui: t.devEui,
        cfg: flow.get('ex_cfg') || {},
        cfgSrc: flow.get('ex_cfg_src') || {},
        cmds: (flow.get('ex_cmds') || []).slice(-12).reverse(),
        lastReport: flow.get('ex_lastReport') || null,
        lastBoot: flow.get('ex_lastBoot') || null,
        lastLog: flow.get('ex_lastLog') || null,
        error: flow.get('ex_cfg_error') || null,
        t: Date.now()
    }
};
