import gradio as gr
import json
import os
import subprocess
import traceback
import zipfile

def get_dataset_files():
    datasets_dir = '/home/jovyan/work/autodataclean/datasets'
    valid_extensions = ['.csv', '.parquet', '.json', '.jsonl']
    file_list = []
    if os.path.exists(datasets_dir) and os.path.isdir(datasets_dir):
        for root, dirs, files in os.walk(datasets_dir):
            for file in files:
                if any(file.lower().endswith(ext) for ext in valid_extensions):
                    file_list.append(os.path.join(root, file))
    return file_list

def get_json_file_path(input_path):
    file_name = os.path.basename(input_path)
    name_without_ext = os.path.splitext(file_name)[0]
    return f"/home/jovyan/autodataclean/auto_{name_without_ext}.json"

def read_json(input_path):
    json_file_path = get_json_file_path(input_path)
    try:
        with open(json_file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        generate_reports_str = "是" if data.get('generate_reports', True) else "否"
        status_message = "清洗策略加载成功。"
        return (
            data.get('input_path', ''),
            data.get('output_path', ''),
            data.get('output_format', ''),
            generate_reports_str,
            "是" if data.get('duplicates', {}).get('remove', True) else "否",
            data.get('outliers', {}).get('method', ''),
            data.get('outliers', {}).get('columns', []),
            data.get('text_cleaning', {}).get('columns', []),
            [(col, config.get('method', ''), config.get('type', ''), config.get('value', '')) for col, config in data.get('missing_value', {}).items()],
            [(col, dtype) for col, dtype in data.get('dtype_conversion', {}).items()],
            data.get('feature_scaling', {}).get('method', ''),
            data.get('feature_scaling', {}).get('columns', []),
            status_message
        )
    except Exception as e:
        error_trace = traceback.format_exc()
        status_message = f"读取 {json_file_path} 文件时发生未知错误: {str(e)}\n错误堆栈信息:\n{error_trace}"
        return (status_message,) * 13

def write_json(input_path, output_path, output_format, generate_reports, duplicates, outliers_method, outliers_columns,
               text_cleaning_columns, missing_values, dtype_conversions, feature_scaling_method, feature_scaling_columns):
    generate_reports_bool = generate_reports == "是"
    duplicates_bool = duplicates == "是"
    outliers_columns = outliers_columns["选择字段"].tolist()
    feature_scaling_columns = feature_scaling_columns["选择字段"].tolist()
    text_cleaning_columns = text_cleaning_columns["选择字段"].tolist()
    missing_value_dict = {}
    for _, row in missing_values.iterrows():
        col = row['列']
        method = row['方法']
        if method == 'fill':
            missing_value_dict[col] = {'method': 'fill', 'value': row['填充值']}
        elif method == 'statistic':
            missing_value_dict[col] = {'method': 'statistic', 'stat': row['类型']}
        else:
            missing_value_dict[col] = {'method': method}
    dtype_conversions_dict = {}
    for _, row in dtype_conversions.iterrows():
        col = row['列']
        dtype = row['类型']
        dtype_conversions_dict[col] = dtype
    data = {
        "input_path": input_path,
        "output_path": output_path,
        "output_format": output_format,
        "generate_reports": generate_reports_bool,
        "duplicates": {
            "remove": duplicates_bool
        },
        "outliers": {
            "method": outliers_method,
            "columns": outliers_columns
        },
        "text_cleaning": {
            "columns": text_cleaning_columns
        },
        "missing_value": missing_value_dict,
        "dtype_conversion": dtype_conversions_dict,
        "feature_scaling": {
            "method": feature_scaling_method,
            "columns": feature_scaling_columns
        }
    }
    try:
        with open(get_json_file_path(input_path), 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4)
        return "JSON配置文件写入成功。"
    except Exception as e:
        return f"写入JSON配置文件时出错: {str(e)}"

def run_llm(input_file_path):
    if not input_file_path:
        return "错误：未选择输入文件，请先选择输入文件。"
    try:
        json_file_path = get_json_file_path(input_file_path)
        result = subprocess.run(['autodataclean', f'--dataset={input_file_path}', '--api_url=http://192.168.200.54:11434/api/generate', '--model_name=deepseek-coder:33b', f'--outfile={json_file_path}'], capture_output=True, text=True, check=True)
        return result.stdout
    except subprocess.CalledProcessError as e:
        return f"执行命令时出错: {e.stderr}"
    except Exception as e:
        return f"发生未知错误: {str(e)}"

def run_clean(input_file_path, output_format):
    try:
        json_file_path = get_json_file_path(input_file_path)
        os.makedirs(os.path.dirname(json_file_path), exist_ok=True)
        result = subprocess.run(['autodataclean', f'--config={json_file_path}'],
                                capture_output=True, text=True, check=True)
        try:
            with open(json_file_path, 'r', encoding='utf-8') as f:
                config_data = json.load(f)
            output_file_path = config_data.get('output_path', '未找到输出路径')
            if output_file_path != '未找到输出路径':
                full_path = output_file_path
                if os.path.exists(full_path):
                    zip_file_path = os.path.join(full_path, 'cleaned_files.zip')

                    with zipfile.ZipFile(zip_file_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                        if os.path.isdir(full_path):
                            for root, dirs, files in os.walk(full_path):
                                for file in files:
                                    file_path = os.path.join(root, file)
                                    if os.path.abspath(file_path) == os.path.abspath(zip_file_path):
                                        continue
                                    arcname = os.path.relpath(file_path, full_path)
                                    zipf.write(file_path, arcname)
                        else:
                            zipf.write(full_path, os.path.basename(full_path))
                        zipf.write(json_file_path, os.path.basename(json_file_path))
                    status_msg = "清洗任务执行成功，ZIP 包已生成，可以下载。"
                    return status_msg, zip_file_path
                else:
                    return "清洗后的文件不存在。", None
            else:
                return "未找到输出路径。", None
        except Exception as e:
            return f"读取配置文件时出错，无法确定输出路径: {str(e)}", None
    except subprocess.CalledProcessError as e:
        return f"执行命令时出错: {e.stderr}", None
    except Exception as e:
        return f"发生未知错误: {str(e)}", None

with gr.Blocks(title="自动化数据清洗工具", theme=gr.themes.Default()) as iface:
    gr.HTML("""
    <style>
    footer {
        display: none !important;
    }
    </style>
    """)
    gr.Markdown("### 自动化数据清洗工具")
    dataset_files = get_dataset_files()
    input_path = gr.Dropdown(label="输入文件路径", choices=dataset_files, value=dataset_files[0] if dataset_files else None)
    status = gr.Textbox(label="状态信息")
    with gr.Row():
        ds_btn = gr.Button("DeepSeek生成清洗策略")
        load_btn = gr.Button("加载清洗策略")
        save_btn = gr.Button("保存清洗策略")
        run_btn = gr.Button("运行清洗")
    with gr.Row():
        output_path = gr.Textbox(label="输出文件路径", interactive=False)
        output_format = gr.Textbox(label="输出文件格式", interactive=False)
    download_file = gr.File(label="下载清洗后的文件", interactive=False)
    with gr.Row():
        generate_reports = gr.Dropdown(label="是否生成报告", choices=["是", "否"], value="是")
        duplicates = gr.Dropdown(label="是否数据去重", choices=["是", "否"], value="是")
    with gr.Accordion("异常值处理", open=True):
        outliers_method = gr.Dropdown(label="方法", choices=["zscore", "iqr"], value="zscore")
        outliers_columns = gr.Dataframe(
            headers=["选择字段"],
            datatype=["str"],
            row_count=(1, "dynamic"),
            col_count=(1, "fixed"),
            interactive=True
        )
    with gr.Accordion("文本清洗", open=True):
        text_cleaning_columns = gr.Dataframe(
            headers=["选择字段"],
            datatype=["str"],
            row_count=(1, "dynamic"),
            col_count=(1, "fixed"),
            interactive=True
        )
    with gr.Accordion("缺失值填充", open=True):
        missing_values = gr.Dataframe(
            headers=["列", "方法", "类型", "填充值"],
            datatype=["str", "str", "str", "str"],
            row_count=(1, "dynamic"),
            col_count=(4, "fixed"),
            interactive=True
        )
    with gr.Accordion("数据类型转换", open=True):
        dtype_conversions = gr.Dataframe(
            headers=["列", "类型"],
            datatype=["str", "str"],
            row_count=(1, "dynamic"),
            col_count=(2, "fixed"),
            interactive=True
        )
    with gr.Accordion("特征缩放", open=True):
        feature_scaling_method = gr.Dropdown(label="方法", choices=["standard", "minmax"], value="standard")
        feature_scaling_columns = gr.Dataframe(
            headers=["选择字段"],
            datatype=["str"],
            row_count=(1, "dynamic"),
            col_count=(1, "fixed"),
            interactive=True
        )
    ds_btn.click(fn=run_llm, inputs=[input_path], outputs=status)
    run_btn.click(fn=run_clean, inputs=[input_path,output_format], outputs=[status, download_file])
    load_btn.click(
        fn=read_json,
        inputs=[input_path],  # 添加 input_path 作为输入
        outputs=[
            input_path, output_path, output_format, generate_reports, duplicates,
            outliers_method, outliers_columns, text_cleaning_columns,
            missing_values, dtype_conversions, feature_scaling_method,
            feature_scaling_columns, status
        ]
    )
    save_btn.click(
        fn=write_json,
        inputs=[
            input_path, output_path, output_format, generate_reports, duplicates,
            outliers_method, outliers_columns, text_cleaning_columns,
            missing_values, dtype_conversions, feature_scaling_method,
            feature_scaling_columns
        ],
        outputs=status
    )

if __name__ == "__main__":
    os.makedirs("/home/jovyan/autodataclean", exist_ok=True)
    username = os.environ.get("JUPYTERHUB_USER", "unknown")
    root_path = f"/user/{username}/autodataclean"
    iface.launch(
        server_name='0.0.0.0',
        server_port=7860,
        allowed_paths=["/home/jovyan/autodataclean"],
        root_path=root_path,
        share=False
    )
