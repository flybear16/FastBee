<template>
<div class="centermap">
    <div class="maptitle">
        <div class="zuo"></div>
        <span class="titletext">设备分布图</span>
        <div class="you"></div>
    </div>
    <div style="height:640px;background-color:#0e2e87;">
        <dv-border-box-8>
            <div ref="map" style="height:600px;width:760px;padding:10px;"></div>
        </dv-border-box-8>
    </div>
</div>
</template>

<script>
import { L, createOsmMap, deviceMarkerIcon } from '@/utils/map.js';
import {
    listAllDeviceShort,
} from "@/api/iot/device";
export default {
    data() {
        return {
            // 设备列表
            deviceList: [],
        };
    },
    created() {
        this.markers = [];
        this.getAllDevice();
    },
    beforeDestroy() {
        this.clearData();
        if (this.deviceMap) {
            this.deviceMap.remove();
            this.deviceMap = null;
            this.markers = [];
        }
    },
    methods: {
        clearData() {
            if (this.timer) {
                clearInterval(this.timer)
                this.timer = null
            }
        },
        //轮询
        switper() {
            if (this.timer) {
                return
            }
            let looper = (a) => {
                this.getAllDevice();
            };
            this.timer = setInterval(looper, 120000);
        },
        /**查询所有设备 */
        getAllDevice() {
            listAllDeviceShort(this.queryParams).then(response => {
                this.deviceList = response.rows;
                this.deviceCount = response.total;
                this.loadMap();
                // 轮询
                this.switper()
            })
        },
        /**加载地图*/
        loadMap() {
            this.$nextTick(() => {
                if (!this.$refs.map) {
                    return;
                }
                if (!this.deviceMap) {
                    this.deviceMap = createOsmMap(this.$refs.map, {
                        center: [37.5, 106],
                        zoom: 5,
                        scrollWheelZoom: false,
                    });
                } else {
                    this.deviceMap.invalidateSize();
                }
                this.renderMarkers();
            });
        },
        renderMarkers() {
            this.markers.forEach((marker) => marker.remove());
            this.markers = [];
            const colors = { 1: '#e8fc05', 2: '#fc3464', 3: '#5de88e', 4: '#eee' };
            this.deviceList.forEach((device) => {
                const lng = Number(device.longitude);
                const lat = Number(device.latitude);
                if (device.longitude == null || device.latitude == null || isNaN(lng) || isNaN(lat)) {
                    return;
                }
                const marker = L.marker([lat, lng], {
                    icon: deviceMarkerIcon(colors[device.status] || colors[4], device.status == 3),
                });
                marker.bindTooltip(this.deviceTooltip(device), {
                    direction: 'top',
                    offset: [0, -10],
                    opacity: 1,
                    className: 'device-tooltip device-tooltip-dark',
                });
                marker.on('click', () => {
                    this.$router.push({
                        path: '/iot/device-edit',
                        query: {
                            t: Date.now(),
                            deviceId: device.deviceId,
                        },
                    });
                });
                marker.addTo(this.deviceMap);
                this.markers.push(marker);
            });
        },
        deviceTooltip(device) {
            var htmlStr = '<div style="padding:5px;line-height:28px;">';
            htmlStr += "设备名称： <span style='color:#FFF'>" + device.deviceName + "</span><br />";
            htmlStr += "设备编号： " + device.serialNumber + "<br />";
            htmlStr += "设备状态： ";
            if (device.status == 1) {
                htmlStr += "<span style='color:#E6A23C'>未激活</span>" + "<br />";
            } else if (device.status == 2) {
                htmlStr += "<span style='color:#F56C6C'>禁用</span>" + "<br />";
            } else if (device.status == 3) {
                htmlStr += "<span style='color:#67C23A'>在线</span>" + "<br />";
            } else if (device.status == 4) {
                htmlStr += "<span style='color:#909399'>离线</span>" + "<br />";
            }
            if (device.isShadow == 1) {
                htmlStr += "设备影子： " + "<span style='color:#67C23A'>启用</span>" + "<br />";
            } else {
                htmlStr += "设备影子： " + "<span style='color:#909399'>未启用</span>" + "<br />";
            }
            htmlStr += "产品名称： " + device.productName + "<br />";
            htmlStr += "固件版本： Version " + device.firmwareVersion + "<br />";
            htmlStr += "激活时间： " + (device.activeTime == null ? '' : device.activeTime) + "<br />";
            htmlStr += "定位方式： ";
            if (device.locationWay == 1) {
                htmlStr += "自动定位" + "<br />";
            } else if (device.locationWay == 2) {
                htmlStr += "设备定位" + "<br />";
            } else if (device.locationWay == 3) {
                htmlStr += "自定义位置" + "<br />";
            } else {
                htmlStr += "未知" + "<br />";
            }
            htmlStr += "所在地址： " + device.networkAddress + "<br />";
            htmlStr += '</div>';
            return htmlStr;
        },
    },
};
</script>

<style lang="scss">
.centermap {
    .maptitle {
        height: 60px;
        display: flex;
        justify-content: center;
        padding-top: 10px;
        box-sizing: border-box;

        .titletext {
            font-size: 28px;
            font-weight: 900;
            letter-spacing: 6px;
            background: linear-gradient(92deg,
                    #0072ff 0%,
                    #00eaff 48.8525390625%,
                    #01aaff 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin: 0 10px;
        }

        .zuo,
        .you {
            background-size: 100% 100%;
            width: 29px;
            height: 20px;
            margin-top: 8px;
        }

        .zuo {
            background: url("../../../assets/bigScreen/img/xiezuo.png") no-repeat;
        }

        .you {
            background: url("../../../assets/bigScreen/img/xieyou.png") no-repeat;
        }
    }
}
</style>
