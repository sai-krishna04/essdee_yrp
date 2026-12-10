<template>
    <div ref="root" style="padding: 15px;">
        <h3 style="text-align:center;padding-top:15px;">Daily Production Report</h3>
        <div style="padding:15px;display:flex;flex-wrap:wrap;align-items:flex-start;">
            <div class="date-input col-md-2" v-show="!isSummaryMode"></div>
            <div class="item-input col-md-3" v-show="isSummaryMode"></div>
            <div class="lot-input col-md-3" v-show="isSummaryMode"></div>
            <div class="from-date-input col-md-2" v-show="isSummaryMode"></div>
            <div class="to-date-input col-md-2" v-show="isSummaryMode"></div>
            <div class="select-field col-md-2"></div>
            <div style="padding-top: 27px;">
                <button class="btn btn-primary" @click="get_report()">Get Report</button>
            </div>
            <div style="padding-top: 27px;padding-left:10px;">
                <button class="btn btn-success" @click="copy_report()" :disabled="copying">
                    {{ copying ? 'Copying...' : 'Copy' }}
                </button>
            </div>
            <div style="padding-top: 30px;padding-left:15px;">
                <label style="cursor:pointer;font-weight:normal;display:flex;align-items:center;gap:6px;">
                    <input type="checkbox" v-model="isSummaryMode" @change="onSummaryToggle" />
                    Check Summary
                </label>
            </div>
        </div>

        <!-- Normal mode -->
        <div v-if="!isSummaryMode">
            <div v-if="report">
                <div style="padding-left:30px;">
                    <h3>Bundle Generated - {{ bundle_generated }}</h3>
                    <h3>Label Printed - {{ label_printed }}</h3>
                    <h3>Created - {{ created }}</h3>
                </div>
                <div v-for="i in items" :key="i" style="padding-left:20px;">
                    <h3> {{ i['style_no'] }} - {{ i['lot_no'] }} ({{i['location']}})</h3>
                    <table class="table table-sm table-bordered">
                        <tr>
                            <td>
                                <table v-if="i.items && i.items.length > 0" class="table table-sm table-bordered">
                                    <tr>
                                        <th>S.No.</th>
                                        <th v-for="(j, idx) in i.attributes" :key="idx">{{ j }}</th>
                                        <th v-for="(j, idx) in i.primary_attribute_values" :key="idx">
                                            {{ j }}
                                        </th>
                                        <th>Today Total</th>
                                        <th>Planned</th>
                                        <th>Cumulative Total</th>
                                        <th>Pending</th>
                                    </tr>
                                    <tr v-for="(j, item1_index) in i.items" :key="item1_index">
                                        <td>{{item1_index + 1}}</td>
                                        <td v-for="(k, idx) in i.attributes" :key="idx">
                                            {{j.attributes[k]}}
                                            <span>
                                                <span v-if="k == colour_attribute && j.is_set_item && j.attributes[j.set_attr] != j.major_attr_value && j.attributes[k]">({{ j.item_keys['major_colour'] }})</span>
                                                <span v-else-if="k == colour_attribute && !j.is_set_item && j.attributes[k] != j.item_keys['major_colour'] && j.attributes[k]">({{ j.item_keys['major_colour'] }})</span>
                                            </span>
                                        </td>
                                        <td v-for="(k, idx) in i.primary_attribute_values" :key="idx">
                                            <div v-if="j.values[k] > 0">
                                                {{ j.values[k] }}
                                                <div
                                                    v-for="p in j.values1[k]"
                                                    :key="p.panel"
                                                    class="panel-pill"
                                                >
                                                    {{ p.panel }} – {{ p.qty }}
                                                </div>
                                            </div>
                                            <div v-else>--</div>
                                        </td>
                                        <th>{{ j['total_qty'] }}</th>
                                        <th>{{ j['planned'] }}</th>
                                        <th>{{ j['cumulative'] }}</th>
                                        <th>{{ j['cumulative'] - j['planned'] }}</th>
                                    </tr>
                                    <tr>
                                        <th>Total</th>
                                        <td v-for="(j, idx) in i.attributes" :key="idx"></td>
                                        <th v-for="(k, idx) in i.primary_attribute_values" :key="idx">{{ i.total_qty[k] ? i.total_qty[k] : 0 }}</th>
                                        <th>{{ i['total_sum'] }}</th>
                                        <th>{{ i['total_planned_sum'] }}</th>
                                        <th>{{ i['total_received_sum'] }}</th>
                                    </tr>
                                </table>
                            </td>
                        </tr>
                    </table>
                </div>
            </div>
            <div v-else>
                <div class="flex justify-center align-center text-muted" style="height: 50vh;">
                    <div>
                        <div class="msg-box no-border">
                            <div>
                                <img src="/assets/frappe/images/ui-states/list-empty-state.svg" alt="Generic Empty State" class="null-state">
                                <p>Nothing to show</p>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- Summary mode -->
        <div v-if="isSummaryMode">
            <div v-if="summaryData.length > 0">
                <div v-for="(dateGroup, dgIdx) in summaryData" :key="dgIdx" style="margin-bottom:30px;">
                    <h3 style="background:#f5f5f5;padding:10px 20px;border-left:4px solid #5e64ff;">
                        {{ formatDate(dateGroup.date) }}
                        <span style="font-size:14px;margin-left:20px;color:#666;">
                            Bundle Generated: {{ dateGroup.bundle_generated }} |
                            Label Printed: {{ dateGroup.label_printed }} |
                            Created: {{ dateGroup.created }}
                        </span>
                    </h3>
                    <div v-for="i in dateGroup.report_data" :key="i.style_no + i.lot_no" style="padding-left:20px;">
                        <h3> {{ i['style_no'] }} - {{ i['lot_no'] }} ({{i['location']}})</h3>
                        <table class="table table-sm table-bordered">
                            <tr>
                                <td>
                                    <table v-if="i.items && i.items.length > 0" class="table table-sm table-bordered">
                                        <tr>
                                            <th>S.No.</th>
                                            <th v-for="(j, idx) in i.attributes" :key="idx">{{ j }}</th>
                                            <th v-for="(j, idx) in i.primary_attribute_values" :key="idx">
                                                {{ j }}
                                            </th>
                                            <th>Today Total</th>
                                            <th>Planned</th>
                                            <th>Cumulative Total</th>
                                            <th>Pending</th>
                                        </tr>
                                        <tr v-for="(j, item1_index) in i.items" :key="item1_index">
                                            <td>{{item1_index + 1}}</td>
                                            <td v-for="(k, idx) in i.attributes" :key="idx">
                                                {{j.attributes[k]}}
                                                <span>
                                                    <span v-if="k == colour_attribute && j.is_set_item && j.attributes[j.set_attr] != j.major_attr_value && j.attributes[k]">({{ j.item_keys['major_colour'] }})</span>
                                                    <span v-else-if="k == colour_attribute && !j.is_set_item && j.attributes[k] != j.item_keys['major_colour'] && j.attributes[k]">({{ j.item_keys['major_colour'] }})</span>
                                                </span>
                                            </td>
                                            <td v-for="(k, idx) in i.primary_attribute_values" :key="idx">
                                                <div v-if="j.values[k] > 0">
                                                    {{ j.values[k] }}
                                                    <div
                                                        v-for="p in j.values1[k]"
                                                        :key="p.panel"
                                                        class="panel-pill"
                                                    >
                                                        {{ p.panel }} – {{ p.qty }}
                                                    </div>
                                                </div>
                                                <div v-else>--</div>
                                            </td>
                                            <th>{{ j['total_qty'] }}</th>
                                            <th>{{ j['planned'] }}</th>
                                            <th>{{ j['cumulative'] }}</th>
                                            <th>{{ j['cumulative'] - j['planned'] }}</th>
                                        </tr>
                                        <tr>
                                            <th>Total</th>
                                            <td v-for="(j, idx) in i.attributes" :key="idx"></td>
                                            <th v-for="(k, idx) in i.primary_attribute_values" :key="idx">{{ i.total_qty[k] ? i.total_qty[k] : 0 }}</th>
                                            <th>{{ i['total_sum'] }}</th>
                                            <th>{{ i['total_planned_sum'] }}</th>
                                            <th>{{ i['total_received_sum'] }}</th>
                                        </tr>
                                    </table>
                                </td>
                            </tr>
                        </table>
                    </div>
                </div>
            </div>
            <div v-else-if="summaryFetched">
                <div class="flex justify-center align-center text-muted" style="height: 50vh;">
                    <div>
                        <div class="msg-box no-border">
                            <div>
                                <img src="/assets/frappe/images/ui-states/list-empty-state.svg" alt="Generic Empty State" class="null-state">
                                <p>Nothing to show</p>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </div>
</template>

<script setup>
import { ref, onMounted } from 'vue';
import { copyElementAsImage } from '../../copyElementAsImage';
import { load_cutting_locations } from '../cuttingLocations';

const colour_attribute = essdee_yrp.get_colour_attribute();

const root = ref(null);
const sample_doc = ref({})
let date_filter = ref(null)
let cutting_location = ref(null)
let items = ref({});
let report = ref(true)
let bundle_generated = ref(0)
let label_printed = ref(0)
let created = ref(0)
let copying = ref(false)

// Summary mode refs
let isSummaryMode = ref(false)
let summaryData = ref([])
let summaryFetched = ref(false)
let item_multiselect = ref(null)
let lot_multiselect = ref(null)
let from_date_filter = ref(null)
let to_date_filter = ref(null)
const SUMMARY_REPORT_KEY = 'cutting-dpr'
const SUMMARY_POLL_MS = 3000
let summaryRequest = 0

onMounted(() => {
    let el = root.value
    date_filter.value = frappe.ui.form.make_control({
        parent: el.querySelector('.date-input'),
        df: {
            fieldtype: 'Date',
            label: 'Date',
            fieldname: 'date',
            reqd: 1,
            default: frappe.datetime.nowdate(),
        },
        doc: sample_doc.value,
        render_input: true,
    });
    cutting_location.value = frappe.ui.form.make_control({
        parent: el.querySelector('.select-field'),
        df: {
            fieldtype: 'Select',
            label: "Cutting Location",
            fieldname: "cutting_location",
        },
        doc: sample_doc.value,
        render_input: true,
    });
    load_cutting_locations(cutting_location.value);
    item_multiselect.value = frappe.ui.form.make_control({
        parent: el.querySelector('.item-input'),
        df: {
            fieldtype: 'MultiSelectList',
            label: 'Item',
            fieldname: 'item',
            options: 'Item',
            get_data: function(txt) {
                return frappe.db.get_link_options('Item', txt);
            }
        },
        doc: sample_doc.value,
        render_input: true,
    });
    lot_multiselect.value = frappe.ui.form.make_control({
        parent: el.querySelector('.lot-input'),
        df: {
            fieldtype: 'MultiSelectList',
            label: 'Lot',
            fieldname: 'lot',
            options: 'SD YRP Lot',
            get_data: function(txt) {
                return frappe.db.get_link_options('SD YRP Lot', txt);
            }
        },
        doc: sample_doc.value,
        render_input: true,
    });
    from_date_filter.value = frappe.ui.form.make_control({
        parent: el.querySelector('.from-date-input'),
        df: {
            fieldtype: 'Date',
            label: 'From Date',
            fieldname: 'from_date',
        },
        doc: sample_doc.value,
        render_input: true,
    });
    to_date_filter.value = frappe.ui.form.make_control({
        parent: el.querySelector('.to-date-input'),
        df: {
            fieldtype: 'Date',
            label: 'To Date',
            fieldname: 'to_date',
        },
        doc: sample_doc.value,
        render_input: true,
    });
});

function formatDate(dateStr) {
    if (!dateStr) return '';
    const parts = dateStr.split('-');
    return `${parts[2]}-${parts[1]}-${parts[0]}`;
}

function onSummaryToggle() {
    report.value = false;
    items.value = {};
    summaryData.value = [];
    summaryFetched.value = false;
    if (item_multiselect.value) {
        item_multiselect.value.set_value([]);
    }
    if (lot_multiselect.value) {
        lot_multiselect.value.set_value([]);
    }
    if (from_date_filter.value) {
        from_date_filter.value.set_value('');
    }
    if (to_date_filter.value) {
        to_date_filter.value.set_value('');
    }
}

async function copy_report(){
    if (copying.value) return
    copying.value = true
    try {
        await copyElementAsImage(root.value)
        frappe.show_alert({ message: 'Copied to clipboard', indicator: 'green' })
    }
    catch (error) {
        frappe.show_alert({ message: 'Copy failed', indicator: 'red' })
    }
    finally {
        copying.value = false
    }
}


function get_report(){
    if (isSummaryMode.value) {
        let selItems = item_multiselect.value ? (item_multiselect.value.get_value() || []) : [];
        let selLots = lot_multiselect.value ? (lot_multiselect.value.get_value() || []) : [];
        let fromDate = from_date_filter.value ? from_date_filter.value.get_value() : null;
        let toDate = to_date_filter.value ? to_date_filter.value.get_value() : null;
        if (fromDate && !toDate) {
            frappe.msgprint(__('Please select To Date'));
            return;
        }
        if (toDate && !fromDate) {
            frappe.msgprint(__('Please select From Date'));
            return;
        }
        if (fromDate && toDate && fromDate > toDate) {
            frappe.msgprint(__('From Date cannot be later than To Date'));
            return;
        }
        let hasDateRange = fromDate && toDate;
        if (!hasDateRange && selItems.length === 0 && selLots.length === 0) {
            frappe.msgprint(__('Please select at least one Item or Lot, or a From Date and To Date range'));
            return;
        }
        const request = ++summaryRequest;
        frappe.call({
            method: 'yrp.api.web_reports.run_web_report',
            args: {
                report_key: SUMMARY_REPORT_KEY,
                filters: {
                    mode: 'summary',
                    items: selItems,
                    lots: selLots,
                    location: cutting_location.value.get_value(),
                    from_date: fromDate || null,
                    to_date: toDate || null,
                },
            },
            freeze: true,
            freeze_message: "Fetching Summary Report",
            callback: (r) => show_summary(r.message, request),
        });
    } else {
        if (!date_filter.value.get_value()) {
            frappe.msgprint(__('Please select a date'));
            return;
        }
        frappe.call({
            method: 'essdee_yrp.cutting.reports.get_daily_production_report',
            args: {
                date: date_filter.value.get_value(),
                location: cutting_location.value.get_value(),
            },
            freeze: true,
            freeze_message: "Fetching Completion Report",
            callback: function (r) {
                if (r.message) {
                    if(r.message.report_data.length > 0){
                        report.value = true
                    }
                    else{
                        report.value = false
                    }
                    items.value = r.message.report_data;
                    bundle_generated.value = r.message.bundle_generated
                    label_printed.value = r.message.label_printed
                    created.value = r.message.created
                }
                else {
                    frappe.msgprint('No data found for the selected date');
                }
            }
        });
    }
}

// Long summary ranges run as a background job; poll it until the result is ready.
function show_summary(envelope, request) {
    if (request !== summaryRequest || !envelope) return;
    const job = envelope.job;
    if (job && ['Queued', 'Started'].includes(job.status)) {
        frappe.show_progress(__('Summary Report'), job.progress || 0, 100, __('Building in the background'));
        setTimeout(() => poll_summary(job.name, request), SUMMARY_POLL_MS);
        return;
    }
    frappe.hide_progress();
    if (job && job.status !== 'Completed') {
        frappe.msgprint(envelope.message || __('The summary report could not be built. Please try again.'));
        return;
    }
    summaryData.value = Array.isArray(envelope.payload) ? envelope.payload : [];
    summaryFetched.value = true;
}

function poll_summary(jobName, request) {
    if (request !== summaryRequest) return;
    frappe.call({
        method: 'yrp.api.web_reports.get_report_job',
        args: { report_key: SUMMARY_REPORT_KEY, job_name: jobName, include_result: 1 },
        callback: (r) => show_summary(r.message, request),
        error: () => frappe.hide_progress(),
    });
}

</script>
<style scoped>
.msg-box {
    padding: var(--padding-xl) var(--padding-md);
    text-align: center;
    color: var(--text-muted);
}
.no-border {
    border: none !important;
}
</style>
