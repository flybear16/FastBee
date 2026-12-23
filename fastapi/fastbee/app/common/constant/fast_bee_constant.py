"""com.fastbee.common.constant.FastBeeConstant (springboot/fastbee-common/src/main/java/com/fastbee/common/constant/FastBeeConstant.java):
an interface of nested interfaces, each holding constants of one area.  Written out by hand:
tools/gen_constants.py reads flat classes only."""


class FastBeeConstant:
    class SERVER:
        UFT8 = "UTF-8"
        GB2312 = "GB2312"
        MQTT = "mqtt"
        PORT = "port"
        ADAPTER = "adapter"
        FRAMEDECODER = "frameDecoder"
        DISPATCHER = "dispatcher"
        DECODER = "decoder"
        ENCODER = "encoder"
        MAXFRAMELENGTH = "maxFrameLength"
        SLICER = "slicer"
        DELIMITERS = "delimiters"
        IDLE = "idle"
        WS_PREFIX = "web-"
        WM_PREFIX = "server-"
        FAST_PHONE = "phone-"
        DEVICE_PING_EXPIRED = 90000  # MQTT平台判定离线时间 keepAlive*1.5

    class CLIENT:
        TOKEN = "fastbee-smart!@#$123"  # 加盐

    class WS:
        HEART_BEAT = "heartbeat"
        HTTP_SERVER_CODEC = "httpServerCodec"
        AGGREGATOR = "aggregator"
        COMPRESSOR = "compressor"
        PROTOCOL = "protocol"
        MQTT_WEBSOCKET = "mqttWebsocket"
        DECODER = "decoder"
        ENCODER = "encoder"
        BROKER_HANDLER = "brokerHandler"

    class TASK:
        DEVICE_STATUS_TASK = "deviceStatusTask"  # 设备上下线任务
        DEVICE_UP_MESSAGE_TASK = "deviceUpMessageTask"  # 设备主动上报任务
        DEVICE_REPLY_MESSAGE_TASK = "deviceReplyMessageTask"  # 设备回调任务
        DEVICE_DOWN_MESSAGE_TASK = "deviceDownMessageTask"  # 设备下行任务
        FUNCTION_INVOKE_TASK = "functionInvokeTask"  # 服务调用(指令下发)任务
        DEVICE_FETCH_PROP_TASK = "deviceFetchPropTask"  # 属性读取任务,区分服务调用
        DEVICE_OTHER_TASK = "deviceOtherMsgTask"  # 设备其他消息处理
        MESSAGE_CONSUME_TASK = "messageConsumeTask"  # 消息消费线程
        MESSAGE_CONSUME_TASK_PUB = "messageConsumeTaskPub"  # 内部消费线程publish
        MESSAGE_CONSUME_TASK_FETCH = "messageConsumeTaskFetch"  # 内部消费线程Fetch
        DELAY_UPGRADE_TASK = "delayUpgradeTask"  # OTA升级延迟队列

    class MQTT:
        UP_TOPIC_SUFFIX = "post"  # 上报平台前缀
        DOWN_TOPIC_SUFFIX = "get"  # 下发设备前缀
        PROPERTY_GET_SIMULATE = "simulate"  # 模拟设备后缀
        PREDIX = "/+/+"
        DUP = "dup"
        QOS = "qos"
        RETAIN = "retain"
        CLEAN_SESSION = "cleanSession"
        REDIS_CHANNEL = "redis"  # 集群方式
        ROCKET_MQ = "rocketmq"

    class CHANNEL:  # 集群，全局发布的消息类型
        DEVICE_STATUS = "device_status"
        PROP_READ = "prop_read"
        PUBLISH = "publish"
        FUNCTION_INVOKE = "function_invoke"
        EVENT = "event"
        OTHER = "other"
        PUBLISH_ACK = "publish_ack"  # Qos1 推送应答
        PUB_REC = "pub_rec"  # Qos2 发布消息收到
        PUB_REL = "pub_rel"  # Qos 发布消息释放
        PUB_COMP = "pub_comp"  # Qos2 发布消息完成
        UPGRADE = "upgrade"
        SUFFIX = "group"
        DEVICE_STATUS_GROUP = DEVICE_STATUS + SUFFIX
        PROP_READ_GROUP = PROP_READ + SUFFIX
        FUNCTION_INVOKE_GROUP = FUNCTION_INVOKE + SUFFIX
        PUBLISH_GROUP = PUBLISH + SUFFIX
        PUBLISH_ACK_GROUP = PUBLISH_ACK + SUFFIX
        PUB_REC_GROUP = PUB_REC + SUFFIX
        PUB_REL_GROUP = PUB_REL + SUFFIX
        PUB_COMP_GROUP = PUB_COMP + SUFFIX
        UPGRADE_GROUP = UPGRADE + SUFFIX

    class REDIS:  # redisKey 定义
        GLOBAL_PREFIX_KEY = "fastbee:"  # redis全局前缀
        DEVICE_STATUS_KEY = "device:status"  # 设备在线状态
        DEVICE_ONLINE_LIST = "device:online:list"  # 在线设备列表
        DEVICE_RUNTIME_DATA = "device:runtime:"  # 设备实时状态key
        DEVICE_PROTOCOL_PARAM = "device:param:"  # 通讯协议参数
        DEVICE_MESSAGE_ID = "device:messageid"  # 设备消息id缓存key
        FIRMWARE_VERSION = "device:firmware:"  # 固件版本key
        DEVICE_MSG = "device:msg:"  # 设备信息
        COLLECT_POINT_CHANGE = "collect:point:change:"  # 采集点变更记录缓存key
        PROP_READ_STORE = "prop:read:store:"  # 属性下发回调
        RECORDINFO_KEY = "sip:recordinfo:"
        DEVICEID_KEY = "sip:deviceid:"
        STREAM_KEY = "sip:stream:"
        INVITE_KEY = "sip:invite:"
        SIP_CSEQ_PREFIX = "sip:CSEQ:"
        DEFAULT_SIP_CONFIG = "sip:config"
        DEFAULT_MEDIA_CONFIG = "sip:mediaconfig"
        MESSAGE_CONNECT_COUNT = "messages:connect:count"  # 当前连接数
        MESSAGE_RETAIN_TOTAL = "message:retain:total"  # 总保留消息
        MESSAGE_TOPIC_TOTAL = "message:topic:total"  # 主题数
        MESSAGE_SEND_TOTAL = "message:send:total"  # 发送消息数
        MESSAGE_RECEIVE_TOTAL = "message:receive:total"  # 接收消息数
        MESSAGE_CONNECT_TOTAL = "message:connect:total"  # 连接次数
        MESSAGE_AUTH_TOTAL = "message:auth:total"  # 认证次数
        MESSAGE_SUBSCRIBE_TOTAL = "message:subscribe:total"  # 订阅次数
        MESSAGE_RECEIVE_TODAY = "message:receive:today"  # 今日接收消息
        MESSAGE_SEND_TODAY = "message:send:today"  # 今日发送消息
        DEVICE_PRE_KEY = "TSLV:"  # 物模型值命名空间：Key：TSLV:{productId}_{deviceNumber}
        TSL_PRE_KEY = "TSL:"  # 物模型命名空间：Key:TSL:{productId}
        POLL_MODBUS_KEY = "poll:modbus"  # modbus缓存指令

    class TOPIC:
        PROP = "properties"  # 属性上报
        EVENT = "events"  # 事件
        FUNCTION = "functions"  # 功能
        MSG_REPLY = "message/reply"  # 非OTA消息回复
        UPGRADE_REPLY = "upgrade/reply"  # OTA升级回复
        SUB_UPGRADE_REPLY = "sub/upgrade/reply"
        SUB = "/sub"  # 网关子设备结尾

    class PROTOCOL:
        ModbusRtu = "MODBUS-RTU"
        YinErDa = "YinErDa"
        JsonObject = "JSONOBJECT"
        JsonArray = "JSON"
        ModbusRtuPak = "MODBUS-RTU-PAK"
        FlowMeter = "FlowMeter"
        RJ45 = "RJ45"
        ModbusToJson = "MODBUS-JSON"
        ModbusToJsonFY = "MODBUS-JSON-FY"
        JsonObject_ChenYi = "JSONOBJECT-CHENYI"
