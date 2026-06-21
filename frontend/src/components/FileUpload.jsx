import React, { useState } from 'react';
import { Upload, message } from 'antd';
import { InboxOutlined } from '@ant-design/icons';

const { Dragger } = Upload;

export default function FileUpload({ onUpload, loading }) {
  const [fileList, setFileList] = useState([]);

  const beforeUpload = (file) => {
    const isCsvOrExcel = file.name.match(/\.(csv|xlsx|xls)$/i);
    if (!isCsvOrExcel) {
      message.error('仅支持 CSV 或 Excel 格式文件!');
      return Upload.LIST_IGNORE;
    }
    const isLt10M = file.size / 1024 / 1024 < 10;
    if (!isLt10M) {
      message.error('文件大小不能超过 10MB!');
      return Upload.LIST_IGNORE;
    }
    return false;
  };

  const handleChange = (info) => {
    const { file, fileList: newFileList } = info;
    setFileList(newFileList.slice(-1));
    if (file.originFileObj) {
      onUpload(file.originFileObj);
    }
  };

  return (
    <Dragger
      name="file"
      multiple={false}
      fileList={fileList}
      beforeUpload={beforeUpload}
      onChange={handleChange}
      accept=".csv,.xlsx,.xls"
      disabled={loading}
      showUploadList={{ showRemoveIcon: true }}
      onRemove={() => setFileList([])}
      className="file-uploader"
    >
      <p className="ant-upload-drag-icon">
        <InboxOutlined />
      </p>
      <p className="ant-upload-text">点击或拖拽文件到此区域上传</p>
      <p className="ant-upload-hint">支持 CSV 或 Excel 格式，单个文件不超过 10MB</p>
    </Dragger>
  );
}
