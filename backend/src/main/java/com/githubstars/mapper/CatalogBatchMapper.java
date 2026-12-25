package com.githubstars.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.githubstars.entity.CatalogBatch;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Select;

@Mapper
public interface CatalogBatchMapper extends BaseMapper<CatalogBatch> {
    @Select("SELECT status FROM catalog_batches ORDER BY id DESC LIMIT 1")
    String lastStatus();
}
